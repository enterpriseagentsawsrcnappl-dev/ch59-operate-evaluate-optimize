import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import OpsAssistant
from app.config import Settings
from app.llm import OfflineModel
from app.seed import seed
from app.store import MemoryStore
from tests.unit.conftest import ENGINEER, FINANCE, OWNER

SO = {"X-Principal-Id": OWNER}
EN = {"X-Principal-Id": ENGINEER}
FN = {"X-Principal-Id": FINANCE}


@pytest.fixture
def client():
    store = MemoryStore()
    seed(store)
    settings = Settings()
    main._state["store"] = store
    main._state["assistant"] = OpsAssistant(store, OfflineModel(), settings)
    return TestClient(main.app)


def test_health_and_identity(client):
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/v1/me", headers=FN).json()["role"] == "finance_reviewer"


def test_missing_and_unknown_principal(client):
    r = client.get("/v1/reports")
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"
    assert client.get("/v1/reports", headers={"X-Principal-Id": "NOBODY"}).status_code == 403


def test_cycle_returns_changes_with_evidence(client):
    body = client.post("/v1/cycles/2026-02", headers=SO).json()
    assert body["report_version"] == 1 and body["changes"]
    assert all(c["evidence"] for c in body["changes"])


def test_cycle_is_service_owner_only(client):
    assert client.post("/v1/cycles/2026-02", headers=EN).status_code == 403


def test_bad_month_is_a_validation_error(client):
    r = client.post("/v1/cycles/2026-13", headers=SO)
    assert r.status_code == 422 and r.json()["code"] == "invalid"


def test_latest_report_and_404_before_a_cycle(client):
    assert client.get("/v1/reports/2026-02", headers=FN).status_code == 404
    client.post("/v1/cycles/2026-02", headers=SO)
    report = client.get("/v1/reports/2026-02", headers=FN).json()
    assert report["quality_pass_rate"] == 84.5 and report["cost_usd"] == 1500.0


def test_engineer_moves_a_change_and_status_is_validated(client):
    change = client.post("/v1/cycles/2026-02", headers=SO).json()["changes"][0]
    assert client.put(f"/v1/changes/{change['id']}/status", json={"status": "in_progress"}, headers=EN).status_code == 200
    assert client.put(f"/v1/changes/{change['id']}/status", json={"status": "archived"}, headers=EN).status_code == 422
    assert client.put(f"/v1/changes/{change['id']}/status", json={"status": "deferred"}, headers=EN).status_code == 403


def test_review_cycle_closes_open_changes(client):
    client.post("/v1/cycles/2026-02", headers=SO)
    moved = client.post("/v1/reviews/2026-02", headers=SO).json()
    assert moved and all(c["status"] == "overdue" for c in moved)
    assert all(c["status"] != "open" for c in client.get("/v1/changes", params={"month": "2026-02"}, headers=SO).json())


def test_report_log_lists_versions(client):
    client.post("/v1/cycles/2026-02", headers=SO)
    client.post("/v1/cycles/2026-02", headers=SO)
    assert [r["version"] for r in client.get("/v1/reports", headers=FN).json()] == [1, 2]


def test_openapi_documents_every_route(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/me", "/v1/cycles/{month}", "/v1/reports", "/v1/reports/{month}", "/v1/changes",
                 "/v1/changes/{change_id}/status", "/v1/reviews/{month}"):
        operation = next(iter(spec["paths"][path].values()))
        assert operation["summary"] and operation["tags"], path
    assert client.get("/docs").status_code == 200
