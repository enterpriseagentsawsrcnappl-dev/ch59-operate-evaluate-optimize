"""Operations assistant: a plain function-calling loop (no approval gate, so no LangGraph).

Each step the model names one allow-listed tool. The loop runs it with the verified principal, keeps only
the arguments that tool declares, and stops at a final message or after `max_agent_steps`. The assistant
compiles the report and proposes changes. It never changes a service or a change status by itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app import tools
from app.config import Settings
from app.llm import ChatModel
from app.store import Store


@dataclass
class CycleResult:
    month: str
    report_id: str | None
    report_version: int | None
    changes: list[dict[str, Any]] = field(default_factory=list)
    summary: str = ""
    tools_used: list[str] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)


class OpsAssistant:
    def __init__(self, store: Store, model: ChatModel, settings: Settings) -> None:
        self._store = store
        self._model = model
        self._settings = settings

    def run(self, principal_id: str | None, month: str) -> CycleResult:
        tools.require_role(self._store, principal_id, {tools.ROLE_OWNER})
        tools.validate_month(month)
        result = CycleResult(month=month, report_id=None, report_version=None)
        done: list[str] = []
        for _ in range(self._settings.max_agent_steps):
            action = self._model.next_step({"month": month, "done": list(done)})
            if "final" in action:
                report = tools.list_reports(self._store, principal_id)
                latest = [r for r in report if r["month"] == month]
                result.trace.append("final")
                if latest:
                    result.report_id, result.report_version = latest[-1]["id"], latest[-1]["version"]
                result.changes = tools.list_changes(self._store, principal_id, month)
                result.summary = self._summary(principal_id, month)
                return result
            name = action.get("tool")
            try:
                if name == "collect_month":
                    tools.collect_month(self._store, principal_id, month)
                elif name == "build_report":
                    report = tools.build_report(self._store, principal_id, month)
                    result.report_id, result.report_version = report["id"], report["version"]
                elif name == "propose_changes":
                    tools.propose_changes(self._store, principal_id, month, self._settings)
                else:
                    result.trace.append(f"refused_tool:{name}")
                    continue
            except tools.ToolError as err:
                result.trace.append(f"tool_error:{name}:{err.code}")
                result.summary = err.message
                return result
            done.append(name)
            result.tools_used.append(name)
            result.trace.append(f"tool:{name}")
        result.trace.append("step_limit")
        return result

    def _summary(self, principal_id: str | None, month: str) -> str:
        snapshot = tools.get_snapshot(self._store, month)
        return self._model.summarise(snapshot) if snapshot else ""
