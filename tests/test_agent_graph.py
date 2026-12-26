from unittest.mock import AsyncMock, patch
import pytest
from langgraph.types import Command

from ai_engineering_sprint_2026.agent_graph import incident_graph
from ai_engineering_sprint_2026.schemas import IncidentTriageResponse, Severity


@pytest.mark.anyio
async def test_hitl_interrupt_and_resume_approve():
    mock_triage = IncidentTriageResponse(
        incident_id="INC-TEST-1",
        severity=Severity.CRITICAL,
        category="infrastructure",
        summary="OOM on node-03",
        recommended_action="Drain jobs and restart backgrounder.",
        confidence=0.95,
        citations=["tableau_oom.md"],
    )
    config = {"configurable": {"thread_id": "INC-TEST-1"}}
    state_in = {
        "request": {
            "incident_id": "INC-TEST-1",
            "source_system": "tableau-server",
            "env": "prod",
            "log_text": "Backgrounder process crashed: out of memory on node-03",
        },
        "api_key": "test-key",
        "model_name": "gemini-3.5-flash-lite",
        "qdrant_url": "http://qdrant:6333",
    }

    triage_mock = AsyncMock(return_value=mock_triage)
    with patch(
        "ai_engineering_sprint_2026.agent_graph.triage_incident_with_llm",
        new=triage_mock,
    ):
        paused = await incident_graph.ainvoke(state_in, config=config)
        assert "__interrupt__" in paused
        assert triage_mock.await_args.kwargs["qdrant_url"] == "http://qdrant:6333"

        resumed = await incident_graph.ainvoke(
            Command(resume={"approved": True, "note": "LGTM"}),
            config=config,
        )
        assert resumed["final_status"] == "executed"
        assert resumed["approval_status"] == "approved"