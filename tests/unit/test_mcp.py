import asyncio

from app import mcp_server
from app.agent import OpsAssistant
from app.config import Settings
from app.llm import OfflineModel
from app.seed import seed
from app.store import MemoryStore
from tests.unit.conftest import OWNER


def _tool_names():
    return {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}


def _bind():
    store = MemoryStore()
    seed(store)
    settings = Settings()
    mcp_server.bind(store, OpsAssistant(store, OfflineModel(), settings), settings)


def test_mcp_server_exposes_the_four_operations_tools():
    assert _tool_names() == {"report.build", "cycle.run", "change.status", "review.close"}


def test_mcp_cycle_tool_runs_the_assistant():
    _bind()
    result = asyncio.run(mcp_server.mcp.call_tool("cycle.run", {"principal_id": OWNER, "month": "2026-02"}))
    assert "propose_changes" in str(result)
