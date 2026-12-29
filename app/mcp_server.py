"""MCP server exposing the operations tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
Each tool takes `principal_id`, which the host verifies; the tool checks the role before acting.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from mcp.server.fastmcp import FastMCP

from app import tools
from app.agent import OpsAssistant
from app.config import Settings, get_settings
from app.llm import build_model
from app.seed import seed
from app.store import Store, build_store

mcp = FastMCP("operate-evaluate-optimise")
_store: Store | None = None
_assistant: OpsAssistant | None = None
_settings: Settings | None = None


def bind(store: Store, assistant: OpsAssistant, settings: Settings) -> None:
    global _store, _assistant, _settings
    _store, _assistant, _settings = store, assistant, settings


def _s() -> Store:
    global _store
    if _store is None:
        settings = get_settings()
        store = build_store(settings.database_url)
        seed(store)
        bind(store, OpsAssistant(store, build_model(settings), settings), settings)
    assert _store is not None
    return _store


def _a() -> OpsAssistant:
    _s()
    assert _assistant is not None
    return _assistant


@mcp.tool(name="report.build")
def report_build(principal_id: str, month: str) -> dict[str, Any]:
    """Build a new report version for a month from the feeds. Service owner or finance reviewer."""
    return tools.build_report(_s(), principal_id, month, datetime.now(UTC))


@mcp.tool(name="cycle.run")
def cycle_run(principal_id: str, month: str) -> dict[str, Any]:
    """Run the monthly assistant: collect, report, propose. Service owner only."""
    result = _a().run(principal_id, month)
    return {**asdict(result), "changes": result.changes}


@mcp.tool(name="change.status")
def change_status(principal_id: str, change_id: str, status: str) -> dict[str, Any]:
    """Move a change to in_progress, done or deferred. Engineers and service owners, with the role limits."""
    return tools.set_change_status(_s(), principal_id, change_id, status, datetime.now(UTC))


@mcp.tool(name="review.close")
def review_close(principal_id: str, month: str) -> list[dict[str, Any]]:
    """End the review cycle for a month; open changes become overdue. Service owner only."""
    return tools.review_cycle(_s(), principal_id, month)


if __name__ == "__main__":
    mcp.run()
