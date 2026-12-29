from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from ai_engineering_sprint_2026.main import app
from ai_engineering_sprint_2026.schemas import IncidentTriageResponse, Severity


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CHECKPOINT_BACKEND", "sqlite")
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(tmp_path / "approval.sqlite"))
    fake = IncidentTriageResponse(
        incident_id="AP-1",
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
        with TestClient(
            app,
            raise_server_exceptions=False,
            headers={"Authorization": "Bearer t-meera"},
        ) as test_client:
            yield test_client


def resume(client, incident_id):
    return client.post("/agent/resume", json={"incident_id": incident_id, "approved": True})


def test_unknown_incident_returns_404(client):
    assert resume(client, "DOES-NOT-EXIST").status_code == 404


def test_second_approval_returns_409(client):
    client.post(
        "/agent/start",
        json={"incident_id": "AP-1", "source_system": "looker", "log_text": "server is down badly"},
                headers={"Authorization": "Bearer t-ravi"},
    )
    assert resume(client, "AP-1").status_code == 200
    assert resume(client, "AP-1").status_code == 409