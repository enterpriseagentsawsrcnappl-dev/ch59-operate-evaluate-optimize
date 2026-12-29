# ch59 Operate, Evaluate and Optimise a Platform Service

An operations review for one agent service (an IT service desk assistant, synthetic). Each month the
service collects quality, cost and incident data from three feeds, builds a report that shows them
together, raises up to five change proposals with the feed rows that justify each one, and tracks each
change until it is done, deferred or overdue. Every report version is kept in a log.

All data is synthetic and operational: no customer data.

## Architecture and flow diagrams

Components ([full diagram](docs/architecture.md)):

```mermaid
flowchart LR
    API["app/main.py FastAPI"] --> Agent["app/agent.py OpsAssistant"]
    MCP["app/mcp_server.py FastMCP"] --> Agent
    Agent --> Model["app/llm.py model"]
    Agent --> Tools["app/tools.py feeds, report, changes"]
    Tools --> Store["app/store.py"]
```

Request flow for one monthly cycle ([full diagram](docs/request-flow.md)):

```mermaid
sequenceDiagram
    participant Owner
    participant API
    participant Agent
    participant Tools
    Owner->>API: POST /v1/cycles/month
    API->>Agent: run
    Agent->>Tools: collect_month, build_report, propose_changes
    Agent-->>API: report version and changes
    API-->>Owner: 200
```

Assistant loop states ([full diagram](docs/agentic-flow.md)):

```mermaid
stateDiagram-v2
    [*] --> Choose
    Choose --> RunTool : allow-listed step
    Choose --> Refuse : name not in allow-list
    Refuse --> Choose
    RunTool --> Choose : success
    RunTool --> ToolError : ToolError
    Choose --> Final : final message
    Choose --> StepLimit : max_agent_steps
```

MCP tool invocations and role checks ([full diagram](docs/mcp-agent-invocations.md)):

```mermaid
sequenceDiagram
    participant Client as "MCP client"
    participant MCP as "app/mcp_server.py"
    participant Tools as "app/tools.py"
    Client->>MCP: change.status principal_id change_id status
    MCP->>Tools: set_change_status
    Tools->>Tools: require_role owner or engineer, then status limits
```

## Architecture

```
feeds (written by machines, read-only here)
  metric_feed    CloudWatch-style quality and latency rows
  cost_feed      Cost Explorer-style USD rows by service
  incident_feed  ITSM-style incident rows
        |
        v
collect_month -> snapshot (per month)           build_report -> report (versioned log)
        |                                              |
        v                                              v
propose_changes -> up to 5 changes, each with evidence (rules COST-01, QUAL-01, LAT-01, INC-*)
        |
        v
change status: open -> in_progress -> done | deferred;  review_cycle: still open -> overdue
```

| File | Role |
|---|---|
| `app/tools.py` | Feed collection, report build with trend, rule-based proposals with evidence, change tracking, review cycle |
| `app/agent.py` | `OpsAssistant`: a plain function-calling loop over `collect_month`, `build_report`, `propose_changes` (no approval gate, so no LangGraph) |
| `app/llm.py` | `OfflineModel` (default) and `BedrockModel` (summary wording and next step) |
| `app/store.py` | `MemoryStore` (tests) and `PostgresStore` (compose) |
| `app/seed.py` | Synthetic staff and three months of feed rows |
| `app/main.py` | FastAPI routes, error envelope `{code, message}`, Swagger at `/docs` |
| `app/mcp_server.py` | FastMCP server with the same tool functions |

Proposal rules (thresholds in config): `COST-01` cost grows more than 15% month on month;
`QUAL-01` quality pass rate below 85, titled with the weakest intent; `LAT-01` p95 latency above
3000 ms; `INC-<id>` one per high-severity incident. Each proposal stores the feed rows it used as `evidence`.

Roles: `service_owner` (runs the cycle, proposes, defers, closes review), `engineer` (moves work to
`in_progress` or `done`), `finance_reviewer` (reads reports and collected months).

## Endpoints

Swagger UI: `http://localhost:19059/docs`. OpenAPI: `/openapi.json` (9 paths).

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live` | none | Liveness |
| GET | `/health/ready` | none | Readiness |
| GET | `/v1/me` | any | Caller and role |
| POST | `/v1/cycles/{month}` | service owner | Collect, report, propose (the assistant) |
| GET | `/v1/reports` | any | Log of every report version |
| GET | `/v1/reports/{month}` | any | Latest report for a month |
| GET | `/v1/changes?month=` | any | Changes with evidence and status |
| PUT | `/v1/changes/{change_id}/status` | engineer or owner | `in_progress`, `done`, or `deferred` (owner only for deferred) |
| POST | `/v1/reviews/{month}` | service owner | End the review cycle; open changes become `overdue` |

## MCP tools

| Tool | Arguments | Role |
|---|---|---|
| `report.build` | `principal_id`, `month` | service owner or finance reviewer |
| `cycle.run` | `principal_id`, `month` | service owner |
| `change.status` | `principal_id`, `change_id`, `status` | engineer or service owner |
| `review.close` | `principal_id`, `month` | service owner |

## Run with Docker Compose

```
docker compose up --build
curl -X POST -H "X-Principal-Id: SO-001" http://localhost:19059/v1/cycles/2026-02
curl -H "X-Principal-Id: FN-001" http://localhost:19059/v1/reports/2026-02
```

Ports: API `19059`, Postgres `25059` (pgvector image, local demo password only).

## Tests

```
pytest -q tests/unit --cov=app --cov-report=term
```

Measured: **36 tests passed**, total line coverage **94%** of `app/`. The PostgresStore class and the
Bedrock adapter are excluded with `# pragma: no cover`.

Acceptance criteria as tests: `test_monthly_report_is_built_from_feeds_without_manual_entry` (feeds unchanged after
a run), `test_report_shows_quality_cost_and_incidents_together`, `test_every_proposal_cites_its_evidence`,
`test_open_change_reaches_a_status_within_one_review_cycle`. Safety rules: finance cannot propose changes,
engineers cannot defer, a done change cannot change again, duplicate proposals are not created, at most five
proposals, the assistant refuses tools outside its allow-list and leaves every change open for a person.

Verified in Docker Compose (this project): `GET /health/live` returned `{"status":"ok"}` (200);
`POST /v1/cycles/2026-02` as the service owner built report version 1 and proposed changes with evidence
(200), including `COST-01` with the Jan and Feb cost rows; `GET /v1/reports/2026-02` as finance returned the
quality, cost and incident figures with the trend (200); an engineer moved a change to `in_progress` (200);
the same engineer's attempt to defer was refused (403); `POST /v1/reviews/2026-02` moved the open changes to
`overdue` (200); `/openapi.json` listed 9 paths.

## Not exercised

- Amazon CloudWatch, AWS Cost Explorer, Amazon Athena, Amazon QuickSight and AWS Systems Manager are not
  called. The feeds are rows in the local record store that stand in for their output.
- Amazon Bedrock (`BedrockModel`) is implemented for summary wording and next-step choice but needs AWS
  credentials; tests use `OfflineModel`.
- "Monthly report produced without manual data entry": tested with feed rows that the code reads and never
  writes. No scheduler (EventBridge or cron) runs the cycle.
- "Tracked changes reach a status within one review cycle": tested with the review endpoint. No real
  review meeting or ticket system is connected.
- No dashboards, no load test, no infrastructure as code, and no production readiness is claimed.
