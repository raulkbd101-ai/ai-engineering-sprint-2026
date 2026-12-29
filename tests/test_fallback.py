import pytest

from ai_engineering_sprint_2026.llm_service import _fallback_triage
from ai_engineering_sprint_2026.schemas import IncidentRequest


@pytest.mark.parametrize(
    "log_text, expected",
    [
        ("User cannot download the report", "medium"),
        ("The dropdown filter looks wrong", "medium"),
        ("Backgrounder OOM on node-03 crashed", "critical"),
        ("Process ran out of memory", "critical"),
        ("Production server is down", "critical"),
        ("PDT build timeout on Looker", "high"),
        ("Repeated timeouts on extract refresh", "high"),
        ("Query timed out after 600 seconds", "high"),
        ("Site is unreachable from external check", "high"),
        ("Dashboard slowness reported by finance", "high"),
    ],
)
def test_fallback_severity(log_text, expected):
    request = IncidentRequest(
        incident_id="FB-1", source_system="looker", log_text=log_text
    )
    assert _fallback_triage(request).severity.value == expected