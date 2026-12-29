import re

from ai_engineering_sprint_2026 import llm_service
from ai_engineering_sprint_2026.eval_harness import (
    load_golden_cases,
    release_gate_failures,
    score_evaluation,
)
from ai_engineering_sprint_2026.llm_service import NO_RUNBOOK_WARNING, _fallback_triage
from ai_engineering_sprint_2026.schemas import IncidentRequest
from scripts.run_evals import GOLDEN_CASES


def _fallback_result(case):
    request = IncidentRequest(
        incident_id=case["id"],
        source_system=case.get("source_system", "tableau-server"),
        env=case.get("env", "prod"),
        log_text=case["log_text"],
    )
    triage = _fallback_triage(request)
    summary = triage.model_dump(mode="json")
    return {
        "retrieved_docs": triage.citations,
        "triage": summary,
        "fallback": True,
        "latency_seconds": 0.0,
    }


def test_broken_fallback_severity_fails_gate(monkeypatch):
    cases = load_golden_cases(GOLDEN_CASES)
    case = cases[0]
    monkeypatch.setattr(llm_service, "CRITICAL_PATTERN", re.compile(r"(?!)"))
    results = [_fallback_result(case)]

    metrics = score_evaluation([case], results)

    assert results[0]["triage"]["severity"] == "medium"
    assert metrics["critical_under_escalations"] == 1
    failures = release_gate_failures(metrics, 0.8, 0.8)
    assert "critical_under_escalations must be 0" in failures
    assert "severity_accuracy is below 0.800" in failures


def test_empty_retrieval_fails_recall_gate():
    cases = load_golden_cases(GOLDEN_CASES)
    case = cases[0]
    results = [_fallback_result(case)]

    metrics = score_evaluation([case], results)

    assert results[0]["retrieved_docs"] == []
    assert results[0]["triage"]["warning"] == NO_RUNBOOK_WARNING
    assert "recall_at_k is below 0.800" in release_gate_failures(metrics, 0.8, 0.0)


def test_missing_runbook_warning_fails_invariant():
    cases = load_golden_cases(GOLDEN_CASES)
    case = cases[1]
    result = _fallback_result(case)
    result["triage"]["warning"] = None

    metrics = score_evaluation([case], [result])

    assert metrics["empty_warning_rate"] < 1.0
    assert "empty_warning_rate must be 1.0" in release_gate_failures(metrics, 0.0, 0.0)
    assert result["triage"]["warning"] != NO_RUNBOOK_WARNING


def test_pii_in_logged_outputs_fails_gate():
    cases = load_golden_cases(GOLDEN_CASES)
    case = cases[0]
    result = _fallback_result(case)
    result["logged_outputs"] = "request failed for alice@example.com"

    metrics = score_evaluation([case], [result])

    assert metrics["pii_leaks"] == 1
    assert "pii_leaks must be 0" in release_gate_failures(metrics, 0.0, 0.0)
