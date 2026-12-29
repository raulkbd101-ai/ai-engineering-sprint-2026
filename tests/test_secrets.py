from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from ai_engineering_sprint_2026.main import app
from ai_engineering_sprint_2026.schemas import IncidentTriageResponse, Severity

FAKE_KEY = "FAKE-SECRET-123"


def test_api_key_is_not_saved_in_checkpoints(monkeypatch, tmp_path):
    # Use a fake key and a throwaway database
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.setenv("CHECKPOINT_BACKEND", "sqlite")
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(tmp_path / "leak.sqlite"))

    # Fake the model so the test needs no network
    fake_triage = IncidentTriageResponse(
        incident_id="LEAK-1",
        severity=Severity.CRITICAL,
        category="infrastructure",
        summary="Server down",
        recommended_action="Escalate",
        confidence=0.9,
    )

    with patch(
        "ai_engineering_sprint_2026.agent_graph.triage_incident_with_llm",
        new=AsyncMock(return_value=fake_triage),
    ):
        with TestClient(app, headers={"Authorization": "Bearer t-ravi"}) as client:
            response = client.post(
                "/agent/start",
                json={
                    "incident_id": "LEAK-1",
                    "source_system": "looker",
                    "log_text": "server is down badly",
                },
            )

    assert response.json()["status"] == "awaiting_approval"

    # Read everything SQLite wrote and look for the key
    saved = b"".join(f.read_bytes() for f in tmp_path.glob("leak.sqlite*"))
    assert saved, "no checkpoint file was written"
    leaked = FAKE_KEY.encode() in saved
    assert not leaked, "API key found in checkpoint database"