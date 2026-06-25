# Eldercare Assistant — Submission Write-Up

## Problem Statement
As the population ages, managing independent eldercare becomes increasingly complex for families. Caregivers frequently struggle to coordinate doctor visits, monitor daily medication compliance, and keep track of dosages. Mismanaged prescriptions or missed appointments can lead to severe health consequences. Eldercare Assistant acts as an intelligent, automated bridge—managing schedules, answering medical compliance questions, and logging records, while ensuring human caregivers retain ultimate scheduling control.

---

## Solution Architecture
The assistant uses a multi-agent orchestration architecture managed by an ADK 2.0 Workflow. Every message is securely validated and routed:

```mermaid
graph TD
    User([User / Caregiver]) --> START[START]
    START --> SecurityCheck[Security Checkpoint Node]
    
    SecurityCheck -->|SECURITY_EVENT| SecEvent[Security Event Node]
    SecurityCheck -->|SAFE| Orchestrator[Orchestrator Agent]
    
    Orchestrator --> RouteOrch{Route Orchestrator}
    
    RouteOrch -->|requires_approval| ApprovalNode[Human-in-the-Loop Approval]
    RouteOrch -->|final| FinalOutput[Final Output Node]
    
    ApprovalNode -->|Resumed| Orchestrator
    SecEvent --> FinalOutput
    
    subgraph SubAgents [Sub-agents]
        medication_manager[Medication Manager]
        appointment_coordinator[Appointment Coordinator]
    end

    Orchestrator -.->|AgentTool| medication_manager
    Orchestrator -.->|AgentTool| appointment_coordinator

    subgraph MCPServer [MCP Server]
        mcp_tools[get_medication_schedule<br>record_medication_taken<br>get_doctor_availability<br>schedule_doctor_visit]
    end

    medication_manager ===>|stdio| MCPServer
    appointment_coordinator ===>|stdio| MCPServer
```

---

## Concepts Used

1. **ADK Workflow (Graph)**: Manages state transitions, security checks, sub-agent coordination, and pauses for human approval. Implemented in [app/agent.py](file:///c:/Users/pavan/OneDrive/Desktop/ap-workspce/eldercare-assistant/app/agent.py#L253-L273).
2. **LlmAgent**: Used to define specific personas for different domains. The `orchestrator`, `medication_manager`, and `appointment_coordinator` are all instances of `LlmAgent` defined in [app/agent.py](file:///c:/Users/pavan/OneDrive/Desktop/ap-workspce/eldercare-assistant/app/agent.py#L87-L147).
3. **AgentTool**: Enables the `orchestrator` to delegate subtasks to the specialized sub-agents dynamically. Set up in [app/agent.py](file:///c:/Users/pavan/OneDrive/Desktop/ap-workspce/eldercare-assistant/app/agent.py#L143).
4. **MCP Server**: Implements domain-specific tools via the MCP Python SDK. Tools are defined in [app/mcp_server.py](file:///c:/Users/pavan/OneDrive/Desktop/ap-workspce/eldercare-assistant/app/mcp_server.py) and called by the agents via stdio transport.
5. **Security Checkpoint**: Intercepts user inputs at the entrypoint of the graph to redact PII, block prompt injections, and check consent. Implemented in [app/agent.py](file:///c:/Users/pavan/OneDrive/Desktop/ap-workspce/eldercare-assistant/app/agent.py#L150-L201).
6. **Agents CLI & Dev Tooling**: The project is structured, dependency-configured, and scaffolded using the `agents-cli` framework. Configured via [pyproject.toml](file:///c:/Users/pavan/OneDrive/Desktop/ap-workspce/eldercare-assistant/pyproject.toml) and automated with the [Makefile](file:///c:/Users/pavan/OneDrive/Desktop/ap-workspce/eldercare-assistant/Makefile).

---

## Security Design
To protect sensitive medical and personal data, Eldercare Assistant implements three layers of security at the `security_checkpoint` node:
- **PII Redaction**: Regular expressions scrub Social Security Numbers (SSN), phone numbers, and insurance IDs from all user text inputs before reaching any LLM.
- **Prompt Injection Detection**: Blocks known jailbreak phrases (e.g., "ignore previous instructions") by routing them to a terminal warning node (`security_event`), bypassing the LLM.
- **Consent Checks**: Evaluates if the action is authorized.
- **Structured Audit Logs**: Every execution records a JSON log containing metadata (timestamp, session ID, PII status, and severity) to allow compliance audits.

---

## MCP Server Design
The MCP Server ([app/mcp_server.py](file:///c:/Users/pavan/OneDrive/Desktop/ap-workspce/eldercare-assistant/app/mcp_server.py)) implements 4 core tools:
- `get_medication_schedule()`: Reads current medications, dosages, frequency, and intake logs.
- `record_medication_taken(name, timestamp)`: Logs that a patient has successfully taken a medication.
- `get_doctor_availability()`: Retrieves available slots for clinic visits.
- `schedule_doctor_visit(doctor, slot)`: Books and removes a slot from the database.

---

## Human-in-the-Loop (HITL) Flow
To prevent accidental or unauthorized bookings, the assistant enforces a human approval step:
1. When a user asks to book an appointment, the orchestrator sets `needs_approval=True` and provides the reason.
2. The `route_orchestrator` intercepts this and routes the execution to `approval_node`.
3. The `approval_node` yields a `RequestInput` event, halting the workflow and prompting the caregiver.
4. The workflow pauses until the caregiver inputs `yes` or `no`, after which it loops back to the orchestrator to commit or cancel the scheduling task.

---

## Demo Walkthrough
*Please refer to the 3 main test cases in the [README.md](file:///c:/Users/pavan/OneDrive/Desktop/ap-workspce/eldercare-assistant/README.md#L76-L101) to run these flows:*
1. **Medication Query**: Standard query delegating to the medication manager and fetching data via MCP.
2. **Interactive Appointment Booking**: Showing the HITL pause and resume mechanism.
3. **Prompt Injection Block**: Demonstrating safety guardrails.

---

## Impact & Value Statement
Eldercare Assistant gives families peace of mind. Caregivers no longer need to worry if medication was forgotten or struggle to match doctor calendars manually. It simplifies coordination, enforces security, and keeps humans firmly in control of critical decisions—ultimately promoting better health compliance and reducing caregiver burnout.
