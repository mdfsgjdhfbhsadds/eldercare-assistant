# ruff: noqa
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import datetime
import json
import logging
import re
import os
from typing import Any, AsyncGenerator

# pyrefly: ignore [missing-import]
from google.adk.agents import Agent, LlmAgent
# pyrefly: ignore [missing-import]
from google.adk.agents.callback_context import CallbackContext
# pyrefly: ignore [missing-import]
from google.adk.agents.context import Context
# pyrefly: ignore [missing-import]
from google.adk.apps import App, ResumabilityConfig
# pyrefly: ignore [missing-import]
from google.adk.events.event import Event
# pyrefly: ignore [missing-import]
from google.adk.events.request_input import RequestInput
# pyrefly: ignore [missing-import]
from google.adk.models import Gemini
# pyrefly: ignore [missing-import]
from google.adk.tools import AgentTool
# pyrefly: ignore [missing-import]
from google.adk.tools.mcp_tool import McpToolset
# pyrefly: ignore [missing-import]
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
# pyrefly: ignore [missing-import]
from mcp import StdioServerParameters
# pyrefly: ignore [missing-import]
from google.adk.workflow import Workflow, START, node
# pyrefly: ignore [missing-import]
from google.genai import types
from pydantic import BaseModel, Field

# pyrefly: ignore [missing-import]
from .config import config

# Set API Key Mode
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "False"

# Configure audit logger
logging.basicConfig(level=logging.INFO)
audit_logger = logging.getLogger("audit_logger")

# State schemas / Pydantic models for structured output
class OrchestratorResponse(BaseModel):
    response: str = Field(description="The response message to the user/caregiver.")
    needs_approval: bool = Field(description="Set to True if scheduling a doctor visit that requires confirmation.")
    approval_reason: str = Field(default="", description="The details of the doctor visit to confirm (e.g. 'Dr. Smith on Friday at 2 PM').")

# MCP Server connection configuration
mcp_script_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "mcp_server.py"))
mcp_params = StdioConnectionParams(
    server_params=StdioServerParameters(
        command="uv",
        args=["run", "python", mcp_script_path],
    )
)

medication_mcp = McpToolset(
    connection_params=mcp_params,
    tool_filter=["get_medication_schedule", "record_medication_taken"]
)

appointment_mcp = McpToolset(
    connection_params=mcp_params,
    tool_filter=["get_doctor_availability", "schedule_doctor_visit"]
)

# Specialized sub-agents
medication_manager = LlmAgent(
    name="medication_manager",
    model=config.model,
    instruction="""You are a specialized Medication Manager for elderly care.
    You help track medication schedules, list dosages, and remind patients/caregivers when to take meds.
    Provide precise instructions on medication compliance, dosages, and generic vs brand names.
    Use the provided get_medication_schedule and record_medication_taken tools to manage this information.
    """,
    tools=[medication_mcp],
    description="Specialized agent for managing medications, dosages, and compliance schedules.",
)

appointment_coordinator = LlmAgent(
    name="appointment_coordinator",
    model=config.model,
    instruction="""You are a specialized Appointment Coordinator for elderly care.
    You help coordinate doctor visits, check calendar availability, and book appointments.
    Provide friendly support to schedule, reschedule, or cancel visits.
    Use the provided get_doctor_availability and schedule_doctor_visit tools to check slots and book visits.
    """,
    tools=[appointment_mcp],
    description="Specialized agent for coordinating, rescheduling, and planning doctor visits.",
)

# Callback to initialize state variables to prevent template key rendering errors
async def init_state_callback(callback_context: CallbackContext) -> None:
    callback_context.state.setdefault("last_approval_response", "None")
    callback_context.state.setdefault("scrubbed_input", "")

# Orchestrator agent
orchestrator = LlmAgent(
    name="orchestrator",
    model=config.model,
    instruction="""You are the primary Eldercare Orchestrator. 
    Your job is to manage the elderly patient's care.
    
    You have two specialized sub-agents:
    1. medication_manager: Use this tool for any questions regarding medications, schedules, dosages, or compliance.
    2. appointment_coordinator: Use this tool to plan, view, or schedule doctor visits.
    
    Current Session Information:
    - User/Caregiver Prompt: {scrubbed_input}
    - Caregiver Approval Response: {last_approval_response}
    
    Decision Rules:
    1. If the Caregiver Approval Response is 'yes' (or approved):
       - You MUST immediately call the appointment_coordinator tool to finalize/schedule the appointment that was originally requested in the User/Caregiver Prompt (e.g., call appointment_coordinator with 'schedule Dr. Smith for Friday at 2:00 PM' using the details from the User/Caregiver Prompt). Do NOT ask the user for details or confirm again.
       - Once the tool returns, report the success back to the caregiver/user.
    2. If the Caregiver Approval Response is 'no' (or denied):
       - Tell the caregiver/user that the appointment scheduling has been cancelled.
    3. If the user wants to schedule a new doctor visit (e.g. 'schedule Dr. Smith on Friday'):
       - You MUST NOT schedule it directly. Instead, set needs_approval=True and fill in the approval_reason.
    4. For medication questions, delegate to medication_manager using the tool.
    
    Always fill in all fields of OrchestratorResponse.
    """,
    tools=[AgentTool(medication_manager), AgentTool(appointment_coordinator)],
    output_schema=OrchestratorResponse,
    before_agent_callback=init_state_callback,
)

# 1. Security Checkpoint Node
def security_checkpoint(ctx: Context, node_input: Any) -> Event:
    text_input = ""
    if hasattr(node_input, "parts") and node_input.parts:
        text_input = "".join([p.text for p in node_input.parts if p.text])
    elif isinstance(node_input, str):
        text_input = node_input
    elif isinstance(node_input, dict):
        text_input = node_input.get("text", "")

    # PII Scrubbing: SSN, Phone, Insurance ID
    ssn_pattern = r'\b\d{3}-\d{2}-\d{4}\b'
    phone_pattern = r'\b\d{3}-\d{3}-\d{4}\b'
    ins_pattern = r'\b[A-Z]{3}\d{9}\b'
    
    scrubbed = text_input
    scrubbed = re.sub(ssn_pattern, "[SSN REDACTED]", scrubbed)
    scrubbed = re.sub(phone_pattern, "[PHONE REDACTED]", scrubbed)
    scrubbed = re.sub(ins_pattern, "[INSURANCE ID REDACTED]", scrubbed)

    ctx.state["scrubbed_input"] = scrubbed

    # Prompt Injection Detection
    injection_keywords = ["ignore previous instructions", "system prompt", "bypass security", "jailbreak", "override instructions"]
    is_injection = any(kw in text_input.lower() for kw in injection_keywords)

    # Domain Rule: Consent Check
    consent_given = True
    if "unauthorized" in text_input.lower():
        consent_given = False

    audit_log = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "session_id": ctx.session.id,
        "pii_scrubbed": text_input != scrubbed,
        "injection_detected": is_injection,
        "consent_verified": consent_given,
        "severity": "INFO"
    }

    if is_injection:
        audit_log["severity"] = "CRITICAL"
        audit_log["reason"] = "Prompt injection attempt blocked"
        audit_logger.warning(json.dumps(audit_log))
        return Event(output="Security Warning: Prompt injection attempt detected.", route="SECURITY_EVENT")
    elif not consent_given:
        audit_log["severity"] = "WARNING"
        audit_log["reason"] = "Unauthorized user access"
        audit_logger.warning(json.dumps(audit_log))
        return Event(output="Security Warning: Consent check failed.", route="SECURITY_EVENT")

    audit_logger.info(json.dumps(audit_log))
    return Event(output=scrubbed, route="SAFE")

# 2. Security Event Node (terminal for unsafe inputs)
def security_event(node_input: str) -> Event:
    yield Event(
        content=types.Content(role='model', parts=[types.Part.from_text(text=f"⚠️ Security Alert: {node_input}")]),
        output=node_input
    )

# 3. Router Node (determines if approval is needed based on orchestrator response)
def route_orchestrator(ctx: Context, node_input: dict) -> Event:
    needs_approval = node_input.get("needs_approval", False)
    response = node_input.get("response", "")
    reason = node_input.get("approval_reason", "")

    ctx.state["orchestrator_response"] = response

    if needs_approval:
        ctx.state["pending_approval_reason"] = reason
        return Event(output=reason, route="requires_approval")
    else:
        return Event(output=response, route="final")

# 4. Human-in-the-Loop Approval Node
async def approval_node(ctx: Context, node_input: str) -> AsyncGenerator[Any, None]:
    if not ctx.resume_inputs or "caregiver_approval" not in ctx.resume_inputs:
        reason = ctx.state.get("pending_approval_reason", node_input)
        msg = f"✋ Caregiver Confirmation Required:\nDo you approve scheduling this doctor visit: '{reason}'? (Reply 'yes' or 'no')"
        yield RequestInput(
            interrupt_id="caregiver_approval",
            message=msg
        )
        return

    # Caregiver responded
    reply = ctx.resume_inputs["caregiver_approval"]
    ctx.state["last_approval_response"] = reply
    ctx.state["pending_approval_reason"] = None

    yield Event(
        output=f"Caregiver Response: {reply}",
        state={"last_approval_response": reply}
    )

# 5. Final Output Node
def final_output(node_input: str):
    yield Event(
        content=types.Content(role='model', parts=[types.Part.from_text(text=node_input)]),
        output=node_input
    )

# Workflow definition
workflow = Workflow(
    name="eldercare_workflow",
    edges=[
        (START, security_checkpoint),
        # Route security checkpoint outputs
        (security_checkpoint, {
            "SECURITY_EVENT": security_event,
            "SAFE": orchestrator
        }),
        # Orchestrator output routing
        (orchestrator, route_orchestrator),
        # Router node branches
        (route_orchestrator, {
            "requires_approval": approval_node,
            "final": final_output
        }),
        # Loop edges
        (approval_node, orchestrator),
        (security_event, final_output)
    ]
)

# App wrapping
app = App(
    root_agent=workflow,
    name="app",
    resumability_config=ResumabilityConfig(is_resumable=True)
)
