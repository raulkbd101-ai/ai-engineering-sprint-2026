from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from ai_engineering_sprint_2026.main import app
from ai_engineering_sprint_2026.schemas import IncidentTriageResponse, Severity


def test_personal_data_never_reaches_model_or_database(monkeypatch, tmp_path):
    monkeypatch.setenv("CHECKPOINT_BACKEND", "sqlite")
    monkeypatch.setenv("CHECKPOINT_SQLITE_PATH", str(tmp_path / "pii.sqlite"))
    fake = IncidentTriageResponse(
        incident_id="PII-1",
        severity=Severity.CRITICAL,
        category="infrastructure",
        summary="Server down",
        recommended_action="Restart",
        confidence=0.9,
    )
    model = AsyncMock(return_value=fake)

    with patch("ai_engineering_sprint_2026.agent_graph.triage_incident_with_llm", new=model):
        with TestClient(app, headers={"Authorization": "Bearer t-ravi"}) as client:
            response = client.post(
                "/agent/start",
                json={
                    "incident_id": "PII-1",
                    "source_system": "looker",
                    "log_text": "server down, contact asha@example.com",
                },
            )

    assert response.status_code == 200
    seen_by_model = model.await_args.kwargs["request"].log_text
    assert seen_by_model == "server down, contact [REDACTED_EMAIL]"
    saved = b"".join(f.read_bytes() for f in tmp_path.glob("pii.sqlite*"))
    assert saved, "no checkpoint file was written"
    assert b"asha@example.com" not in saved