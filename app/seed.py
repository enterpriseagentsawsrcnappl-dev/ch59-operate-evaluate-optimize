"""Demo data: staff and three months of synthetic feed rows (metrics, cost, incidents). No customer data."""

from __future__ import annotations

from app.store import Store

STAFF = [
    {"id": "SO-001", "name": "Synthetic Service Owner", "role": "service_owner"},
    {"id": "EN-001", "name": "Synthetic Engineer", "role": "engineer"},
    {"id": "FN-001", "name": "Synthetic Finance Reviewer", "role": "finance_reviewer"},
]

MONTHS = ["2026-01", "2026-02", "2026-03"]
METRICS = {
    "2026-01": {"quality_pass_rate": 88.0, "latency_p95_ms": 2400.0, "intent_pass_rate:password_reset": 92.0,
                "intent_pass_rate:billing": 89.0},
    "2026-02": {"quality_pass_rate": 84.5, "latency_p95_ms": 3400.0, "intent_pass_rate:password_reset": 70.0,
                "intent_pass_rate:billing": 88.0},
    "2026-03": {"quality_pass_rate": 86.0, "latency_p95_ms": 2900.0, "intent_pass_rate:password_reset": 85.0,
                "intent_pass_rate:billing": 87.0},
}
COST = {  # USD per month by service, as Cost Explorer would report
    "2026-01": {"bedrock": 820.0, "lambda": 140.0, "opensearch": 240.0},
    "2026-02": {"bedrock": 1010.0, "lambda": 150.0, "opensearch": 340.0},
    "2026-03": {"bedrock": 960.0, "lambda": 155.0, "opensearch": 335.0},
}
INCIDENTS = [
    {"id": "INC-1901", "month": "2026-01", "severity": "low", "category": "login", "resolved_hours": 2.0},
    {"id": "INC-2001", "month": "2026-02", "severity": "high", "category": "retrieval", "resolved_hours": 9.5},
    {"id": "INC-2002", "month": "2026-02", "severity": "medium", "category": "billing", "resolved_hours": 4.0},
    {"id": "INC-2101", "month": "2026-03", "severity": "medium", "category": "login", "resolved_hours": 3.0},
]


def make_feeds() -> dict[str, list[dict]]:
    metric_rows = [{"id": f"{m}:{k}", "month": m, "metric": k, "value": v, "source": "cloudwatch"}
                   for m, values in METRICS.items() for k, v in values.items()]
    cost_rows = [{"id": f"{m}:{s}", "month": m, "service": s, "usd": usd, "source": "cost-explorer"}
                 for m, services in COST.items() for s, usd in services.items()]
    incident_rows = [{**i, "source": "itsm"} for i in INCIDENTS]
    return {"metric_feed": metric_rows, "cost_feed": cost_rows, "incident_feed": incident_rows}


def seed(store: Store) -> None:
    if store.list("staff"):
        return
    for person in STAFF:
        store.put("staff", person)
    for kind, rows in make_feeds().items():
        for row in rows:
            store.put(kind, row)
