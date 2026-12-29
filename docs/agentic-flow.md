# Agentic flow: assistant loop states

This state diagram shows the function-calling loop in `app/agent.py`. The model names one step per turn, the loop runs only the three allow-listed tools, and the loop ends at a final message, a tool error or the step limit. The assistant never changes a change status itself; every change stays open for a person.

```mermaid
stateDiagram-v2
    [*] --> Choose : run after owner and month check
    state "model picks next step" as Choose
    state "run allow-listed tool" as RunTool
    state "refuse tool outside allow-list" as Refuse
    Choose --> RunTool : collect_month, build_report or propose_changes
    Choose --> Refuse : name not in allow-list
    Refuse --> Choose : step counted, loop continues
    RunTool --> Choose : success, step added to done
    RunTool --> ToolError : ToolError raised
    Choose --> Final : final message
    Choose --> StepLimit : max_agent_steps reached
    Final --> [*] : summary and changes returned
    ToolError --> [*] : error code and message returned
    StepLimit --> [*] : trace ends with step_limit
```
