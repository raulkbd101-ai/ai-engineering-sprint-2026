from fastapi import FastAPI
from .schemas import IncidentRequest, IncidentTriageResponse, Severity

app = FastAPI(
    title="AI Incident Triage Platform",
    version="0.1.0",
    description="Day 1: FastAPI + Pydantic v2 strict contract layer (LLM integration on Day 2).",
)


@app.get("/health")
async def health_check():
    return {"status": "ok", "service": "ai-incident-triage"}


@app.post("/triage", response_model=IncidentTriageResponse)
async def triage_incident(request: IncidentRequest):
    # Deterministic stub for Day 1; replaced with live Gemini + LangGraph later
    lower_log = request.log_text.lower()
    if "out of memory" in lower_log or "down" in lower_log:
        severity = Severity.CRITICAL
        category = "infrastructure"
        action = "Restart impacted worker node and escalate to on-call SRE."
    elif "timeout" in lower_log or "slow" in lower_log:
        severity = Severity.HIGH
        category = "performance"
        action = "Check active query concurrency and warehouse cache hit rate."
    else:
        severity = Severity.MEDIUM
        category = "general"
        action = "Review full application logs and verify recent deployments."

    return IncidentTriageResponse(
        incident_id=request.incident_id,
        severity=severity,
        category=category,
        summary=f"Detected potential {category} issue in {request.source_system}.",
        recommended_action=action,
        confidence=0.85,
    )