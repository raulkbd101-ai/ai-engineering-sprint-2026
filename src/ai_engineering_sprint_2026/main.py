from fastapi import FastAPI
from .config import get_settings
from .llm_service import triage_incident_with_llm
from .schemas import IncidentRequest, IncidentTriageResponse
from langgraph.types import Command
from pydantic import BaseModel

from .agent_graph import incident_graph

app = FastAPI(
    title="AI Incident Triage Platform",
    version="0.2.0",
    description="Day 2: FastAPI + Pydantic v2 + Gemini structured output + Langfuse tracing.",
)

class ApprovalRequest(BaseModel):
    incident_id: str
    approved: bool
    note: str = ""


@app.get("/health")
async def health_check():
    settings = get_settings()
    return {
        "status": "ok",
        "service": "ai-incident-triage",
        "llm_configured": bool(settings.gemini_api_key),
        "model": settings.gemini_model,
    }


@app.post("/triage", response_model=IncidentTriageResponse)
async def triage_incident(request: IncidentRequest):
    settings = get_settings()
    return await triage_incident_with_llm(
        request=request,
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
    )

@app.post("/agent/start")
async def start_agent_workflow(request: IncidentRequest):
    settings = get_settings()
    config = {"configurable": {"thread_id": request.incident_id}}

    result = await incident_graph.ainvoke(
        {
            "request": request.model_dump(mode="json"),
            "api_key": settings.gemini_api_key,
            "model_name": settings.gemini_model,
        },
        config=config,
    )

    if "__interrupt__" in result:
        payload = result["__interrupt__"][0].value
        return {
            "status": "awaiting_approval",
            "thread_id": request.incident_id,
            "interrupt": payload,
            "triage": result.get("triage"),
        }

    return {
        "status": result.get("final_status", "completed"),
        "thread_id": request.incident_id,
        "triage": result.get("triage"),
        "execution_log": result.get("execution_log"),
    }


@app.post("/agent/resume")
async def resume_agent_workflow(approval: ApprovalRequest):
    config = {"configurable": {"thread_id": approval.incident_id}}
    result = await incident_graph.ainvoke(
        Command(resume={"approved": approval.approved, "note": approval.note}),
        config=config,
    )
    return {
        "status": result.get("final_status"),
        "thread_id": approval.incident_id,
        "approval_status": result.get("approval_status"),
        "reviewer_note": result.get("reviewer_note"),
        "execution_log": result.get("execution_log"),
    }