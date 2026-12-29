# MCP tool invocations and checks

This sequence shows how an MCP client calls the FastMCP tools in `app/mcp_server.py` and where each role check runs. Every tool receives `principal_id`, and the function in `app/tools.py` checks the role before it acts. `cycle.run` runs the assistant loop, which refuses any tool name outside its allow-list, and `change.status` applies the engineer and service owner limits, so a deferred change needs the owner.

```mermaid
sequenceDiagram
    participant Client as "MCP client"
    participant MCP as "app/mcp_server.py"
    participant Agent as "app/agent.py"
    participant Tools as "app/tools.py"
    Client->>MCP: report.build principal_id month
    MCP->>Tools: build_report
    Tools->>Tools: require_role service_owner or finance_reviewer
    Client->>MCP: cycle.run principal_id month
    MCP->>Agent: run
    Agent->>Tools: require_role service_owner
    Agent->>Tools: allow-listed steps only
    Agent-->>MCP: CycleResult
    Client->>MCP: change.status principal_id change_id status
    MCP->>Tools: set_change_status
    Tools->>Tools: require_role owner or engineer, then status limits
    Client->>MCP: review.close principal_id month
    MCP->>Tools: review_cycle
    Tools->>Tools: require_role service_owner, open changes become overdue
```
