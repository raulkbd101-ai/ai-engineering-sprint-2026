from datetime import datetime, timezone
from typing import Literal, TypedDict

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from .config import get_settings

from .llm_service import triage_incident_with_llm
from .schemas import IncidentRequest, IncidentTriageResponse


class IncidentState(TypedDict, total=False):
    request: dict
    model_name: str
    qdrant_url: str
    triage: dict
    approval_status: str
    reviewer_note: str
    raised_by: str
    decided_by: str
    decided_at: str
    final_status: str
    execution_log: str


async def triage_node(state: IncidentState) -> dict:
    """Step 1: Reuse Hybrid RAG + Gemini triage."""
    req = IncidentRequest.model_validate(state["request"])
    result: IncidentTriageResponse = await triage_incident_with_llm(
        request=req,
        api_key=get_settings().gemini_api_key,
        model_name=state["model_name"],
        qdrant_url=state.get("qdrant_url", "http://localhost:6333"),
    )
    return {"triage": result.model_dump(mode="json")}


def route_by_severity(state: IncidentState) -> Literal["human_approval", "auto_close"]:
    """Conditional edge: gate high/critical incidents behind human approval."""
    severity = state["triage"]["severity"]
    if severity in {"high", "critical"}:
        return "human_approval"
    return "auto_close"


def human_approval_node(state: IncidentState) -> dict:
    """Step 2 (HITL gate): Pause execution and wait for approve/reject."""
    triage = state["triage"]
    decision = interrupt(
        {
            "incident_id": triage["incident_id"],
            "severity": triage["severity"],
            "recommended_action": triage["recommended_action"],
            "citations": triage.get("citations", []),
            "warning": triage.get("warning"),
            "message": "Approve or reject this recommended production action.",
        }
    )
    approved = bool(decision.get("approved", False))
    note = decision.get("note", "")
    return {
        "approval_status": "approved" if approved else "rejected",
        "reviewer_note": note,
        "decided_by": decision.get("decided_by", ""),
        "decided_at": datetime.now(timezone.utc).isoformat(),
    }


def execute_action_node(state: IncidentState) -> dict:
    """Step 3a: Execute approved action or record rejection."""
    triage = state["triage"]
    if state.get("approval_status") == "approved":
        return {
            "final_status": "executed",
            "execution_log": (
                f"Executed action for {triage['incident_id']}: "
                f"{triage['recommended_action']}"
            ),
        }
    return {
        "final_status": "rejected",
        "execution_log": (
            f"Action rejected by reviewer for {triage['incident_id']}. "
            f"Note: {state.get('reviewer_note', '')}"
        ),
    }


def auto_close_node(state: IncidentState) -> dict:
    """Step 3b: Fast-path for low/medium incidents."""
    triage = state["triage"]
    return {
        "approval_status": "not_required",
        "final_status": "auto_resolved",
        "execution_log": (
            f"Low/medium incident {triage['incident_id']} logged for async follow-up."
        ),
    }


def build_incident_graph(checkpointer=None):
    graph = StateGraph(IncidentState)

    graph.add_node("triage", triage_node)
    graph.add_node("human_approval", human_approval_node)
    graph.add_node("execute_action", execute_action_node)
    graph.add_node("auto_close", auto_close_node)

    graph.add_edge(START, "triage")
    graph.add_conditional_edges(
        "triage",
        route_by_severity,
        {
            "human_approval": "human_approval",
            "auto_close": "auto_close",
        },
    )
    graph.add_edge("human_approval", "execute_action")
    graph.add_edge("execute_action", END)
    graph.add_edge("auto_close", END)

    return graph.compile(checkpointer=checkpointer or MemorySaver())


incident_graph = build_incident_graph()