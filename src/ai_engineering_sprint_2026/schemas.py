from enum import Enum
from pydantic import BaseModel, Field, field_validator
from .guardrails import redact_pii

class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IncidentRequest(BaseModel):
    incident_id: str = Field(..., examples=["INC-4092"])
    source_system: str = Field(..., examples=["tableau-server", "snowflake", "looker"])
    env: str = Field(default="prod", examples=["prod", "staging"])
    log_text: str = Field(..., min_length=10, description="Raw error log or ticket description")
    @field_validator("log_text")
    @classmethod
    def remove_personal_data(cls, value: str) -> str:
        cleaned, _ = redact_pii(value)
        return cleaned


class IncidentTriageResponse(BaseModel):
    incident_id: str
    severity: Severity
    category: str = Field(..., examples=["auth", "performance", "pipeline-failure"])
    summary: str
    recommended_action: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    citations: list[str] = Field(default_factory=list)
    warning: str | None = None