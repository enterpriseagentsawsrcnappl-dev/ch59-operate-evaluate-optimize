"""HTTP API for the operations review service. Swagger UI at /docs, OpenAPI at /openapi.json.

The caller identifies itself with X-Principal-Id (set by the gateway). Monthly data comes from feeds, never
from a request body. Errors use the envelope {"code", "message"}.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, FastAPI, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app import tools
from app.agent import OpsAssistant
from app.config import Settings, get_settings
from app.llm import build_model
from app.seed import seed
from app.store import Store, build_store
from app.tools import ToolError

app = FastAPI(
    title="Operate, Evaluate and Optimise the Agent Service (ch59)",
    version="0.1.0",
    description="Monthly quality, cost and incident report built from feeds, up to five evidence-backed change "
                "proposals, change tracking through one review cycle, and a log of reports. Synthetic data only. "
                "PRD: PRD-CH59-OPERATE-EVALUATE-OPTIMIZE.",
)

STATUS_FOR_CODE = {"unauthenticated": 401, "forbidden": 403, "not_found": 404, "conflict": 409, "invalid": 422}
MONTH_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"


class ErrorOut(BaseModel):
    code: str
    message: str


class StaffOut(BaseModel):
    id: str
    name: str
    role: str


class EvidenceOut(BaseModel):
    source: str
    metric: str
    month: str
    value: Any


class ChangeOut(BaseModel):
    id: str
    key: str
    month: str
    title: str
    rationale: str
    evidence: list[EvidenceOut] = Field(description="Feed rows the proposal is based on. Never empty.")
    status: str
    owner: str
    history: list[str]


class ChangeStatusIn(BaseModel):
    status: str = Field(pattern="^(in_progress|done|deferred)$")


class ReportOut(BaseModel):
    id: str
    month: str
    version: int
    quality_pass_rate: float | None
    latency_p95_ms: float | None
    cost_usd: float
    cost_growth: float | None
    cost_by_service: dict[str, float]
    incidents: dict[str, Any]
    intent_pass_rates: dict[str, float]
    trend: list[dict[str, Any]]
    generated_at: str


class CycleOut(BaseModel):
    month: str
    report_id: str | None
    report_version: int | None
    changes: list[ChangeOut]
    summary: str
    tools_used: list[str]
    trace: list[str]


_state: dict[str, Any] = {}


def get_store() -> Store:
    return _state["store"]


def get_principal(request: Request) -> str:
    principal = request.headers.get("X-Principal-Id")
    if not principal:
        raise ToolError("unauthenticated", "X-Principal-Id header is required")
    return principal


@app.on_event("startup")
def startup() -> None:
    settings: Settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    _state["store"] = store
    _state["assistant"] = OpsAssistant(store, build_model(settings), settings)
    mcp_server.bind(store, _state["assistant"], settings)


@app.exception_handler(ToolError)
async def tool_error(request: Request, exc: ToolError) -> JSONResponse:
    return JSONResponse(status_code=STATUS_FOR_CODE.get(exc.code, 400), content={"code": exc.code, "message": exc.message})


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0]
    where = ".".join(str(part) for part in first.get("loc", []))
    return JSONResponse(status_code=422, content={"code": "invalid", "message": f"{where}: {first.get('msg')}"})


@app.get("/health/live", tags=["health"], summary="Liveness probe")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
def ready() -> dict[str, Any]:
    settings = get_settings()
    return {"status": "ok", "model": settings.model_provider, "store": "postgres" if settings.database_url else "memory"}


@app.get("/v1/me", response_model=StaffOut, tags=["identity"], summary="Who the caller is and its role",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def me(principal: str = Depends(get_principal), store: Store = Depends(get_store)) -> StaffOut:
    return StaffOut(**tools.require_role(store, principal, tools.ALL_ROLES))


@app.post("/v1/cycles/{month}", response_model=CycleOut, tags=["reports"],
          summary="Run the monthly cycle: collect feeds, build the report, propose changes (service owner)",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def run_cycle(month: str = Path(pattern=MONTH_PATTERN), principal: str = Depends(get_principal),
              store: Store = Depends(get_store)) -> CycleOut:
    result = _state["assistant"].run(principal, month)
    changes = [ChangeOut(**c) for c in result.changes]
    return CycleOut(month=result.month, report_id=result.report_id, report_version=result.report_version,
                    changes=changes, summary=result.summary, tools_used=result.tools_used, trace=result.trace)


@app.get("/v1/reports", response_model=list[ReportOut], tags=["reports"], summary="Log of every report version",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def reports(principal: str = Depends(get_principal), store: Store = Depends(get_store)) -> list[ReportOut]:
    return [ReportOut(**r) for r in tools.list_reports(store, principal)]


@app.get("/v1/reports/{month}", response_model=ReportOut, tags=["reports"],
         summary="Latest report for a month (quality, cost and incidents together)",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def latest_report(month: str = Path(pattern=MONTH_PATTERN), principal: str = Depends(get_principal),
                  store: Store = Depends(get_store)) -> ReportOut:
    matching = [r for r in tools.list_reports(store, principal) if r["month"] == month]
    if not matching:
        raise ToolError("not_found", "no report for that month; run the cycle first")
    return ReportOut(**matching[-1])


@app.get("/v1/changes", response_model=list[ChangeOut], tags=["changes"],
         summary="Proposed changes for a month, with their evidence and status",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def changes(month: str = Query(pattern=MONTH_PATTERN), principal: str = Depends(get_principal),
            store: Store = Depends(get_store)) -> list[ChangeOut]:
    return [ChangeOut(**c) for c in tools.list_changes(store, principal, month)]


@app.put("/v1/changes/{change_id}/status", response_model=ChangeOut, tags=["changes"],
         summary="Move a change to in_progress, done or deferred (engineer, or service owner for deferred)",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut},
                    409: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def set_status(change_id: str, body: ChangeStatusIn, principal: str = Depends(get_principal),
               store: Store = Depends(get_store)) -> ChangeOut:
    return ChangeOut(**tools.set_change_status(store, principal, change_id, body.status, datetime.now(UTC)))


@app.post("/v1/reviews/{month}", response_model=list[ChangeOut], tags=["changes"],
          summary="End the review cycle: changes still open become overdue (service owner)",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 422: {"model": ErrorOut}})
def review(month: str = Path(pattern=MONTH_PATTERN), principal: str = Depends(get_principal),
           store: Store = Depends(get_store)) -> list[ChangeOut]:
    return [ChangeOut(**c) for c in tools.review_cycle(store, principal, month)]
