from enum import Enum
from pydantic import BaseModel, Field


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IncidentRequest(BaseModel):
    incident_id: str = Field(..., examples=["INC-4092"])
    source_system: str = Field(..., examples=["tableau-server", "snowflake", "looker"])
    log_text: str = Field(..., min_length=10, description="Raw error log or ticket description")


class IncidentTriageResponse(BaseModel):
    incident_id: str
    severity: Severity
    category: str = Field(..., examples=["auth", "performance", "pipeline-failure"])
    summary: str
    recommended_action: str
    confidence: float = Field(..., ge=0.0, le=1.0)