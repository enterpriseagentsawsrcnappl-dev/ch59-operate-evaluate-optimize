# Request flow: monthly cycle

This sequence follows one `POST /v1/cycles/{month}` request through the API, the assistant loop, the tools and the store, back to the response. The assistant calls each allow-listed step once in order (collect, report, propose), then ends with a final message and returns the latest report version and its changes. Every proposal is stored with the feed rows it used as evidence.

```mermaid
sequenceDiagram
    participant Caller as Service owner
    participant API as "app/main.py"
    participant Agent as "app/agent.py OpsAssistant"
    participant Model as "app/llm.py"
    participant Tools as "app/tools.py"
    participant Store as "app/store.py"
    Caller->>API: POST /v1/cycles/month
    API->>Agent: run(principal, month)
    Agent->>Tools: require_role service_owner and validate_month
    loop up to max_agent_steps
        Agent->>Model: next_step(month, done)
        Model-->>Agent: tool name or final
        alt allow-listed tool
            Agent->>Tools: collect_month, build_report or propose_changes
            Tools->>Store: read feeds, write snapshot, report or change
        else final message
            Agent->>Tools: list_reports and list_changes
            Agent->>Model: summarise snapshot
        end
    end
    Agent-->>API: CycleResult with report version, changes and trace
    API-->>Caller: 200 response
```
