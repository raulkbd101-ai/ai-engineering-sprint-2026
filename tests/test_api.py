from fastapi.testclient import TestClient
from ai_engineering_sprint_2026.main import app

client = TestClient(app)


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_triage_critical_incident():
    payload = {
        "incident_id": "INC-1001",
        "source_system": "tableau-server",
        "log_text": "Backgrounder process crashed: out of memory on node-03",
    }
    response = client.post("/triage", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["severity"] == "critical"
    assert data["category"] == "infrastructure"


def test_triage_rejects_short_log():
    payload = {
        "incident_id": "INC-1002",
        "source_system": "looker",
        "log_text": "fail",
    }
    response = client.post("/triage", json=payload)
    assert response.status_code == 422  # Pydantic validation blocks bad input