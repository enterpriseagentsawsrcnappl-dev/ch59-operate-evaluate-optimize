# Architecture: components

This diagram shows the components of the operations review and how they relate. The FastAPI routes and the FastMCP server both call the same tool functions in `app/tools.py`, and the monthly cycle runs through the `OpsAssistant` loop in `app/agent.py`. The three feeds are rows in the local record store that stand in for CloudWatch, Cost Explorer and ITSM output; the AWS services are not called.

```mermaid
flowchart LR
    Client["Caller with X-Principal-Id"]
    MCPClient["MCP client"]
    API["app/main.py FastAPI routes"]
    MCP["app/mcp_server.py FastMCP tools"]
    Agent["app/agent.py OpsAssistant loop"]
    Model["app/llm.py OfflineModel or BedrockModel"]
    Tools["app/tools.py feeds, report, proposals, changes, review"]
    Store["app/store.py MemoryStore or PostgresStore"]
    Feeds["metric_feed, cost_feed, incident_feed stand-in rows"]
    Seed["app/seed.py synthetic staff and three months of feeds"]
    Config["app/config.py thresholds and max_agent_steps"]
    Client --> API
    MCPClient --> MCP
    API --> Agent
    API --> Tools
    MCP --> Agent
    MCP --> Tools
    Agent --> Model
    Agent --> Tools
    Tools --> Store
    Feeds --> Store
    Seed --> Store
    Config --> Agent
    Config --> Tools
```
