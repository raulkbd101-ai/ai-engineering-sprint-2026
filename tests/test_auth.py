from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from ai_engineering_sprint_2026.main import app
from ai_engineering_sprint_2026.schemas import IncidentTriageResponse, Severity

INCIDENT = {"incident_id": "SEC-1", "source_system": "looker", "log_text": "server is down badly"}
APPROVE = {"incident_id": "SEC-1", "approved": True}


def auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CHECKPOINT_BACKEND", "sqlite")
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(tmp_path / "auth.sqlite"))
    fake = IncidentTriageResponse(
        incident_id="SEC-1",
        severity=Severity.CRITICAL,
        category="infrastructure",
        summary="Server down",
        recommended_action="Restart",
        confidence=0.9,
    )
    with patch(
        "ai_engineering_sprint_2026.agent_graph.triage_incident_with_llm",
        new=AsyncMock(return_value=fake),
    ):
        with TestClient(app) as test_client:
            yield test_client


def test_no_token_is_401(client):
    assert client.post("/agent/start", json=INCIDENT).status_code == 401
    assert client.post("/agent/resume", json=APPROVE).status_code == 401


def test_responder_cannot_approve(client):
    client.post("/agent/start", json=INCIDENT, headers=auth("t-ravi"))
    assert client.post("/agent/resume", json=APPROVE, headers=auth("t-ravi")).status_code == 403


def test_approver_cannot_approve_own_incident(client):
    client.post("/agent/start", json=INCIDENT, headers=auth("t-meera"))
    assert client.post("/agent/resume", json=APPROVE, headers=auth("t-meera")).status_code == 403


def test_incident_cannot_be_raised_twice(client):
    client.post("/agent/start", json=INCIDENT, headers=auth("t-meera"))
    again = client.post("/agent/start", json=INCIDENT, headers=auth("t-ravi"))
    assert again.status_code == 409


def test_second_person_approves_and_is_recorded(client):
    client.post("/agent/start", json=INCIDENT, headers=auth("t-ravi"))
    body = client.post("/agent/resume", json=APPROVE, headers=auth("t-meera")).json()
    assert body["status"] == "executed"
    assert body["raised_by"] == "ravi"
    assert body["decided_by"] == "meera"
    assert body["decided_at"]