from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from ai_engineering_sprint_2026.main import app
from ai_engineering_sprint_2026.schemas import IncidentTriageResponse, Severity

client = TestClient(app)


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_triage_critical_incident():
    mock_result = IncidentTriageResponse(
        incident_id="INC-1001",
        severity=Severity.CRITICAL,
        category="infrastructure",
        summary="Backgrounder OOM on node-03.",
        recommended_action="Drain jobs and restart backgrounder.",
        confidence=0.94,
        citations=["tableau_oom.md"],
    )
    payload = {
        "incident_id": "INC-1001",
        "source_system": "tableau-server",
        "env": "prod",
        "log_text": "Backgrounder process crashed: out of memory on node-03",
    }
    with patch(
        "ai_engineering_sprint_2026.main.triage_incident_with_llm",
        new=AsyncMock(return_value=mock_result),
    ):
        response = client.post("/triage", json=payload)

    assert response.status_code == 200
    data = response.json()
    assert data["severity"] == "critical"
    assert data["category"] == "infrastructure"
    assert data["citations"] == ["tableau_oom.md"]


def test_triage_rejects_short_log():
    payload = {
        "incident_id": "INC-1002",
        "source_system": "looker",
        "log_text": "fail",
    }
    response = client.post("/triage", json=payload)
    assert response.status_code == 422