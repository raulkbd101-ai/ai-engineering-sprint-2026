from unittest.mock import MagicMock, patch

import pytest

from ai_engineering_sprint_2026 import llm_service
from ai_engineering_sprint_2026.schemas import IncidentRequest

MODEL_JSON = (
    '{"incident_id":"R-1","severity":"high","category":"memory",'
    '"summary":"OOM","recommended_action":"Restart","confidence":0.95,'
    '"warning":"made up by the model"}'
)
REQUEST = IncidentRequest(
    incident_id="R-1", source_system="tableau-server", log_text="Backgrounder OOM on node-03"
)


async def run_triage(retrieval):
    client = MagicMock()
    client.models.generate_content.return_value.text = MODEL_JSON
    with (
        patch.object(llm_service, "retrieve_hybrid_runbooks", retrieval),
        patch.object(llm_service.genai, "Client", return_value=client),
        patch.object(llm_service, "get_client"),
    ):
        return await llm_service.triage_incident_with_llm(REQUEST, "test-key", "test-model")


@pytest.mark.anyio
async def test_warns_when_retrieval_fails():
    result = await run_triage(MagicMock(side_effect=RuntimeError("Qdrant down")))
    assert result.citations == []
    assert result.warning == llm_service.NO_RUNBOOK_WARNING


@pytest.mark.anyio
async def test_no_warning_when_runbook_found():
    doc = {"source_file": "tableau_oom.md", "env": "prod", "text": "Drain jobs."}
    result = await run_triage(MagicMock(return_value=[doc]))
    assert result.citations == ["tableau_oom.md"]
    assert result.warning is None