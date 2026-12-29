import pytest

from app import tools
from app.tools import ToolError
from tests.unit.conftest import ENGINEER, FINANCE, OWNER, feed_kinds


def _feed_counts(store):
    return {k: len(store.list(k)) for k in feed_kinds()}


def test_monthly_report_is_built_from_feeds_without_manual_entry(store, settings):
    # PRD acceptance: the monthly report is produced without manual data entry.
    before = _feed_counts(store)
    tools.build_report(store, OWNER, "2026-02")
    tools.propose_changes(store, OWNER, "2026-02", settings)
    assert _feed_counts(store) == before
    assert store.get("report", store.list("report")[0]["id"]) is not None


def test_report_shows_quality_cost_and_incidents_together(store):
    # PRD acceptance: the report shows quality, cost and incidents together.
    report = tools.build_report(store, OWNER, "2026-02")
    assert report["quality_pass_rate"] == 84.5
    assert report["cost_usd"] == 1500.0
    assert report["incidents"]["count"] == 2 and report["incidents"]["high"] == 1


def test_cost_growth_is_measured_against_the_previous_month(store):
    assert tools.build_report(store, OWNER, "2026-02")["cost_growth"] == 0.25


def test_trend_lists_every_collected_month(store):
    tools.collect_month(store, OWNER, "2026-01")
    tools.collect_month(store, OWNER, "2026-02")
    tools.collect_month(store, OWNER, "2026-03")
    assert [t["month"] for t in tools.build_report(store, OWNER, "2026-03")["trend"]] == ["2026-01", "2026-02", "2026-03"]


def test_every_proposal_cites_its_evidence(store, settings):
    # PRD acceptance: every proposal cites its evidence.
    changes = tools.propose_changes(store, OWNER, "2026-02", settings)
    assert changes
    for change in changes:
        assert change["evidence"] and all({"source", "metric", "month", "value"} <= set(e) for e in change["evidence"])


def test_low_quality_proposes_eval_cases_for_the_weakest_intent(store, settings):
    changes = tools.propose_changes(store, OWNER, "2026-02", settings)
    quality = next(c for c in changes if c["key"] == "QUAL-01")
    assert "password_reset" in quality["title"]


def test_high_severity_incident_proposes_a_runbook_step(store, settings):
    changes = tools.propose_changes(store, OWNER, "2026-02", settings)
    assert any(c["key"] == "INC-INC-2001" and "retrieval" in c["title"] for c in changes)


def test_latency_over_the_ceiling_proposes_caching(store, settings):
    changes = tools.propose_changes(store, OWNER, "2026-02", settings)
    assert any(c["key"] == "LAT-01" for c in changes)


def test_cost_proposal_fires_on_growth_and_not_on_a_fall(store, settings):
    assert any(c["key"] == "COST-01" for c in tools.propose_changes(store, OWNER, "2026-02", settings))
    assert not any(c["key"] == "COST-01" for c in tools.propose_changes(store, OWNER, "2026-03", settings))


def test_at_most_max_proposals_are_raised(store, settings):
    settings.max_proposals = 2
    assert len(tools.propose_changes(store, OWNER, "2026-02", settings)) == 2


def test_rerunning_proposals_does_not_duplicate_them(store, settings):
    first = tools.propose_changes(store, OWNER, "2026-02", settings)
    again = tools.propose_changes(store, OWNER, "2026-02", settings)
    assert first and again == [] and len(tools.list_changes(store, OWNER, "2026-02")) == len(first)


def test_engineer_moves_work_to_done_and_owner_can_defer(store, settings):
    change = tools.propose_changes(store, OWNER, "2026-02", settings)[0]
    tools.set_change_status(store, ENGINEER, change["id"], "in_progress")
    done = tools.set_change_status(store, ENGINEER, change["id"], "done")
    assert done["status"] == "done" and done["history"][-1].startswith("done@")
    other = tools.propose_changes(store, OWNER, "2026-02", settings)
    assert other == []   # all proposals already exist for February


def test_engineer_cannot_defer_a_change(store, settings):
    change = tools.propose_changes(store, OWNER, "2026-02", settings)[0]
    with pytest.raises(ToolError) as err:
        tools.set_change_status(store, ENGINEER, change["id"], "deferred")
    assert err.value.code == "forbidden"


def test_done_change_cannot_change_status_again(store, settings):
    change = tools.propose_changes(store, OWNER, "2026-02", settings)[0]
    tools.set_change_status(store, ENGINEER, change["id"], "done")
    with pytest.raises(ToolError) as err:
        tools.set_change_status(store, OWNER, change["id"], "deferred")
    assert err.value.code == "conflict"


def test_open_change_reaches_a_status_within_one_review_cycle(store, settings):
    # PRD acceptance: tracked changes reach a status within one review cycle.
    tools.propose_changes(store, OWNER, "2026-02", settings)
    moved = tools.review_cycle(store, OWNER, "2026-02")
    assert moved and all(c["status"] == "overdue" for c in moved)
    assert all(c["status"] != "open" for c in tools.list_changes(store, OWNER, "2026-02"))


def test_report_log_keeps_every_version(store):
    tools.build_report(store, OWNER, "2026-02")
    second = tools.build_report(store, OWNER, "2026-02")
    assert second["version"] == 2
    assert [r["version"] for r in tools.list_reports(store, FINANCE) if r["month"] == "2026-02"] == [1, 2]


def test_finance_can_read_reports_but_not_propose_changes(store, settings):
    assert tools.build_report(store, FINANCE, "2026-02")["month"] == "2026-02"
    with pytest.raises(ToolError) as err:
        tools.propose_changes(store, FINANCE, "2026-02", settings)
    assert err.value.code == "forbidden"


def test_unknown_principal_and_bad_month_are_refused(store):
    with pytest.raises(ToolError) as err:
        tools.build_report(store, "NOBODY", "2026-02")
    assert err.value.code == "forbidden"
    with pytest.raises(ToolError) as err:
        tools.build_report(store, OWNER, "2026-13")
    assert err.value.code == "invalid"
