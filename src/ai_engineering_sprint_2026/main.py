from fastapi import FastAPI
from .config import get_settings
from .llm_service import triage_incident_with_llm
from .schemas import IncidentRequest, IncidentTriageResponse

app = FastAPI(
    title="AI Incident Triage Platform",
    version="0.2.0",
    description="Day 2: FastAPI + Pydantic v2 + Gemini structured output + Langfuse tracing.",
)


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