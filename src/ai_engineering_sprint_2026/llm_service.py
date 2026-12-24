import asyncio
import logging
from google import genai
from google.genai import types
from langfuse import get_client

from .schemas import IncidentRequest, IncidentTriageResponse, Severity

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = """You are an enterprise SRE and BI Platform Architect triage engine.
Analyze the incident log and classify severity, category, summary, recommended_action, and confidence.
Be concise, concrete, and grounded strictly in the provided log."""


def _fallback_triage(request: IncidentRequest) -> IncidentTriageResponse:
    """Deterministic safety net if Gemini is rate-limited or unreachable."""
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
        summary=f"[Fallback] Detected potential {category} issue in {request.source_system}.",
        recommended_action=action,
        confidence=0.60,
    )


async def triage_incident_with_llm(
    request: IncidentRequest,
    api_key: str,
    model_name: str,
) -> IncidentTriageResponse:
    if not api_key:
        return _fallback_triage(request)

    langfuse = get_client()
    client = genai.Client(api_key=api_key)

    prompt = (
        f"Incident ID: {request.incident_id}\n"
        f"Source System: {request.source_system}\n"
        f"Log Text:\n{request.log_text}"
    )

    max_attempts = 3
    last_error: Exception | None = None

    with langfuse.start_as_current_observation(
        as_type="span",
        name="incident-triage-day2",
        input={"incident_id": request.incident_id, "source_system": request.source_system},
    ) as span:
        for attempt in range(1, max_attempts + 1):
            try:
                response = await asyncio.to_thread(
                    client.models.generate_content,
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_INSTRUCTION,
                        response_mime_type="application/json",
                        response_json_schema=IncidentTriageResponse.model_json_schema(),
                        temperature=0.1,
                    ),
                )
                parsed = IncidentTriageResponse.model_validate_json(response.text)
                parsed.incident_id = request.incident_id
                span.update(
                    output={"severity": parsed.severity.value, "category": parsed.category, "attempt": attempt}
                )
                return parsed
            except Exception as exc:
                last_error = exc
                logger.warning("Gemini attempt %s/%s failed: %s", attempt, max_attempts, exc)
                if attempt < max_attempts:
                    await asyncio.sleep(2 ** (attempt - 1))

        logger.error("All Gemini attempts failed (%s); falling back.", last_error)
        fallback = _fallback_triage(request)
        span.update(output={"fallback": True, "error": str(last_error)})
        return fallback