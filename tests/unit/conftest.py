import pytest

from app import tools
from app.agent import OpsAssistant
from app.config import Settings
from app.llm import OfflineModel
from app.seed import seed
from app.store import MemoryStore

OWNER = "SO-001"
ENGINEER = "EN-001"
FINANCE = "FN-001"


@pytest.fixture
def store():
    s = MemoryStore()
    seed(s)
    return s


@pytest.fixture
def settings():
    return Settings(quality_floor=85.0, latency_ceiling_ms=3000.0, cost_growth_limit=0.15, max_proposals=5)


@pytest.fixture
def assistant(store, settings):
    return OpsAssistant(store, OfflineModel(), settings)


def feed_kinds():
    return ("metric_feed", "cost_feed", "incident_feed")
