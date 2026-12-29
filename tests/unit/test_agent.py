from app import tools
from app.agent import OpsAssistant
from app.llm import OfflineModel
from app.tools import ToolError
from tests.unit.conftest import ENGINEER, OWNER


def test_assistant_collects_reports_and_proposes(assistant):
    result = assistant.run(OWNER, "2026-02")
    assert result.tools_used == ["collect_month", "build_report", "propose_changes"]
    assert result.report_version == 1 and result.changes
    assert "quality" in result.summary


def test_assistant_leaves_every_change_open_for_a_person_to_track(assistant):
    result = assistant.run(OWNER, "2026-02")
    assert all(c["status"] == "open" for c in result.changes)


def test_assistant_refuses_a_tool_outside_its_allow_list(store, settings):
    class Rogue(OfflineModel):
        def next_step(self, state):
            if state["done"]:
                return {"final": "stop", "stop": True}
            return {"tool": "change_status"}

    result = OpsAssistant(store, Rogue(), settings).run(OWNER, "2026-02")
    assert "refused_tool:change_status" in result.trace and result.tools_used == []


def test_assistant_requires_the_service_owner(assistant):
    try:
        assistant.run(ENGINEER, "2026-02")
        raise AssertionError("expected forbidden")
    except ToolError as err:
        assert err.code == "forbidden"


def test_assistant_stops_with_the_error_message_when_a_tool_fails(assistant, monkeypatch):
    def refuse(*args, **kwargs):
        raise ToolError("conflict", "feed is being rebuilt")

    monkeypatch.setattr(tools, "build_report", refuse)
    result = assistant.run(OWNER, "2026-02")
    assert result.summary == "feed is being rebuilt"
    assert result.tools_used == ["collect_month"] and "tool_error:build_report:conflict" in result.trace


def test_assistant_stops_at_the_step_limit(store, settings):
    class Loop(OfflineModel):
        def next_step(self, state):
            return {"tool": "collect_month"}

    settings.max_agent_steps = 2
    result = OpsAssistant(store, Loop(), settings).run(OWNER, "2026-02")
    assert result.trace[-1] == "step_limit"
