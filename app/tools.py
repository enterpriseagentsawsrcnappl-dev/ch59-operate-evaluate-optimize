"""Tools for the operations review. Plain Python; the assistant, the REST API and the MCP server all call these.

Inputs come from three feeds (metrics, cost, incidents) that machines write. No person enters monthly data.
Every proposal is built from feed rows and carries that evidence. Roles come from the verified principal.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from app.store import Store

ROLE_OWNER = "service_owner"
ROLE_ENGINEER = "engineer"
ROLE_FINANCE = "finance_reviewer"
ALL_ROLES = {ROLE_OWNER, ROLE_ENGINEER, ROLE_FINANCE}
MONTH_RE = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
CHANGE_STATUSES = ("open", "in_progress", "done", "deferred", "overdue")
ENGINEER_STATUSES = ("in_progress", "done")
OWNER_STATUSES = ("in_progress", "done", "deferred")


class ToolError(Exception):
    """A refused or failed action. `code` maps to an HTTP status in the API."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(UTC)


def require_role(store: Store, principal_id: str | None, roles: set[str]) -> dict[str, Any]:
    """Deny by default: unknown principals and principals without one of `roles` are refused."""
    if not principal_id:
        raise ToolError("unauthenticated", "principal header is required")
    staff = store.get("staff", principal_id)
    if staff is None or staff["role"] not in roles:
        raise ToolError("forbidden", "principal is not allowed to perform this action")
    return staff


def validate_month(month: str) -> str:
    if not MONTH_RE.fullmatch(month or ""):
        raise ToolError("invalid", "month must look like 2026-02")
    return month


def _previous_month(month: str) -> str | None:
    year, mon = int(month[:4]), int(month[5:])
    if mon == 1:
        return f"{year - 1}-12"
    return f"{year}-{mon - 1:02d}"


def collect_month(store: Store, principal_id: str | None, month: str) -> dict[str, Any]:
    """Aggregate the three feeds for one month into a snapshot. Reads feeds only; idempotent."""
    require_role(store, principal_id, {ROLE_OWNER, ROLE_FINANCE})
    validate_month(month)
    return _collect(store, month)


def _collect(store: Store, month: str) -> dict[str, Any]:
    metrics = {m["metric"]: m["value"] for m in store.list("metric_feed") if m["month"] == month}
    intents = {m["metric"].split(":", 1)[1]: m["value"] for m in store.list("metric_feed")
               if m["month"] == month and m["metric"].startswith("intent_pass_rate:")}
    cost_rows = [c for c in store.list("cost_feed") if c["month"] == month]
    incidents = [i for i in store.list("incident_feed") if i["month"] == month]
    snapshot = {
        "id": month, "month": month,
        "quality_pass_rate": metrics.get("quality_pass_rate"),
        "latency_p95_ms": metrics.get("latency_p95_ms"),
        "intent_pass_rates": intents,
        "cost_usd": round(sum(c["usd"] for c in cost_rows), 2),
        "cost_by_service": {c["service"]: c["usd"] for c in cost_rows},
        "incidents": {"count": len(incidents), "high": sum(i["severity"] == "high" for i in incidents),
                      "ids": sorted(i["id"] for i in incidents)},
        "collected_at": None,
    }
    return store.put("snapshot", snapshot)


def get_snapshot(store: Store, month: str) -> dict[str, Any] | None:
    return store.get("snapshot", month)


def _snapshot_or_collect(store: Store, month: str) -> dict[str, Any] | None:
    """A month's snapshot, collected from the feeds when it has not been yet. None if the feeds have no rows."""
    existing = get_snapshot(store, month)
    if existing is not None:
        return existing
    if not any(r["month"] == month for kind in ("metric_feed", "cost_feed", "incident_feed") for r in store.list(kind)):
        return None
    return _collect(store, month)


def build_report(store: Store, principal_id: str | None, month: str, now: datetime | None = None) -> dict[str, Any]:
    """Quality, cost and incidents together, with the trend across the months in the snapshots."""
    require_role(store, principal_id, {ROLE_OWNER, ROLE_FINANCE})
    validate_month(month)
    snapshot = _snapshot_or_collect(store, month)
    previous = _snapshot_or_collect(store, _previous_month(month) or "")
    growth = None
    if previous and previous["cost_usd"]:
        growth = round((snapshot["cost_usd"] - previous["cost_usd"]) / previous["cost_usd"], 4)
    versions = [r for r in store.list("report") if r["month"] == month]
    report = store.put("report", {
        "month": month, "version": len(versions) + 1,
        "quality_pass_rate": snapshot["quality_pass_rate"], "latency_p95_ms": snapshot["latency_p95_ms"],
        "cost_usd": snapshot["cost_usd"], "cost_growth": growth, "cost_by_service": snapshot["cost_by_service"],
        "incidents": snapshot["incidents"], "intent_pass_rates": snapshot["intent_pass_rates"],
        "trend": [{"month": s["month"], "quality_pass_rate": s["quality_pass_rate"], "cost_usd": s["cost_usd"],
                   "incidents": s["incidents"]["count"]} for s in sorted(store.list("snapshot"), key=lambda s: s["month"])],
        "generated_at": _now(now).isoformat(),
    })
    return report


def propose_changes(store: Store, principal_id: str | None, month: str, settings: Any) -> list[dict[str, Any]]:
    """Up to `max_proposals` changes. Each rule that fires cites the feed rows it used as evidence."""
    require_role(store, principal_id, {ROLE_OWNER})
    validate_month(month)
    snapshot = _snapshot_or_collect(store, month)
    previous = _snapshot_or_collect(store, _previous_month(month) or "")
    candidates: list[dict[str, Any]] = []

    if previous and previous["cost_usd"] and (snapshot["cost_usd"] - previous["cost_usd"]) / previous["cost_usd"] > settings.cost_growth_limit:
        growth = round((snapshot["cost_usd"] - previous["cost_usd"]) / previous["cost_usd"], 4)
        candidates.append({
            "key": "COST-01", "title": "Route simple intents to a smaller model",
            "rationale": f"Cost grew {growth:.0%} month on month, above the {settings.cost_growth_limit:.0%} limit.",
            "evidence": [_ev("cost_feed", "cost_usd", month, snapshot["cost_usd"]),
                         _ev("cost_feed", "cost_usd", previous["month"], previous["cost_usd"]),
                         _ev("report", "cost_growth", month, growth)],
        })
    if snapshot["quality_pass_rate"] is not None and snapshot["quality_pass_rate"] < settings.quality_floor:
        weakest = min(snapshot["intent_pass_rates"].items(), key=lambda kv: kv[1], default=None)
        evidence = [_ev("metric_feed", "quality_pass_rate", month, snapshot["quality_pass_rate"])]
        if weakest:
            evidence.append(_ev("metric_feed", f"intent_pass_rate:{weakest[0]}", month, weakest[1]))
        candidates.append({
            "key": "QUAL-01", "title": f"Add eval cases for the weakest intent{f' ({weakest[0]})' if weakest else ''}",
            "rationale": f"Quality pass rate {snapshot['quality_pass_rate']} is below the {settings.quality_floor} floor.",
            "evidence": evidence,
        })
    if snapshot["latency_p95_ms"] is not None and snapshot["latency_p95_ms"] > settings.latency_ceiling_ms:
        candidates.append({
            "key": "LAT-01", "title": "Cache retrieval results for repeated questions",
            "rationale": f"p95 latency {snapshot['latency_p95_ms']} ms is above the {settings.latency_ceiling_ms} ms ceiling.",
            "evidence": [_ev("metric_feed", "latency_p95_ms", month, snapshot["latency_p95_ms"])],
        })
    for incident in [i for i in store.list("incident_feed") if i["month"] == month and i["severity"] == "high"]:
        candidates.append({
            "key": f"INC-{incident['id']}", "title": f"Add a runbook step for {incident['category']} failures",
            "rationale": f"High-severity incident {incident['id']} resolved in {incident['resolved_hours']} hours.",
            "evidence": [_ev("incident_feed", incident["id"], month, incident["resolved_hours"])],
        })

    created = []
    existing_keys = {c["key"] for c in store.list("change") if c["month"] == month}
    for candidate in candidates[: settings.max_proposals]:
        if candidate["key"] in existing_keys:
            continue
        created.append(store.put("change", {
            **candidate, "month": month, "status": "open", "owner": principal_id, "history": ["open"],
        }))
    return created


def _ev(source: str, metric: str, month: str, value: Any) -> dict[str, Any]:
    return {"source": source, "metric": metric, "month": month, "value": value}


def list_changes(store: Store, principal_id: str | None, month: str) -> list[dict[str, Any]]:
    require_role(store, principal_id, ALL_ROLES)
    validate_month(month)
    return sorted((c for c in store.list("change") if c["month"] == month), key=lambda c: c["key"])


def set_change_status(store: Store, principal_id: str | None, change_id: str, status: str,
                      now: datetime | None = None) -> dict[str, Any]:
    """Track a change. Engineers move work to in_progress or done; the service owner may also defer it."""
    staff = require_role(store, principal_id, {ROLE_OWNER, ROLE_ENGINEER})
    change = store.get("change", change_id)
    if change is None:
        raise ToolError("not_found", "change not found")
    allowed = OWNER_STATUSES if staff["role"] == ROLE_OWNER else ENGINEER_STATUSES
    if status not in allowed:
        raise ToolError("forbidden" if status in OWNER_STATUSES else "invalid",
                        f"{staff['role']} may set: {', '.join(allowed)}")
    if change["status"] == "done":
        raise ToolError("conflict", "a done change cannot change status")
    change["status"] = status
    change["history"].append(f"{status}@{_now(now).date().isoformat()}")
    return store.put("change", change)


def review_cycle(store: Store, principal_id: str | None, month: str) -> list[dict[str, Any]]:
    """End of a review cycle: any change still open is marked overdue, so every change has a status."""
    require_role(store, principal_id, {ROLE_OWNER})
    validate_month(month)
    moved = []
    for change in store.list("change"):
        if change["month"] == month and change["status"] == "open":
            change["status"] = "overdue"
            change["history"].append("overdue")
            moved.append(store.put("change", change))
    return moved


def list_reports(store: Store, principal_id: str | None) -> list[dict[str, Any]]:
    require_role(store, principal_id, ALL_ROLES)
    return sorted(store.list("report"), key=lambda r: (r["month"], r["version"]))
