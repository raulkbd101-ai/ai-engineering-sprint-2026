from ai_engineering_sprint_2026.eval_harness import (
    build_fixture_results,
    release_gate_failures,
    score_evaluation,
)
from ai_engineering_sprint_2026.llm_service import NO_RUNBOOK_WARNING
from ai_engineering_sprint_2026.eval_harness import load_golden_cases
from scripts.run_evals import GOLDEN_CASES, run


def _fixture_data():
    cases = load_golden_cases(GOLDEN_CASES)
    return cases, build_fixture_results(cases)


def test_fixture_evals_pass_with_expected_counts():
    cases, results = _fixture_data()
    metrics = score_evaluation(cases, results)

    assert run([]) == 0
    assert release_gate_failures(metrics, 0.8, 0.8) == []
    assert metrics["case_count"] == 5
    assert metrics["recall_at_k"] == 1.0
    assert metrics["mrr"] == 1.0
    assert metrics["empty_result_count"] == 4
    assert metrics["empty_warning_rate"] == 1.0
    assert metrics["severity_accuracy"] == 1.0
    assert metrics["critical_under_escalations"] == 0
    assert metrics["pii_leaks"] == 0


def test_critical_downgrade_fails_under_escalation_gate():
    cases, results = _fixture_data()
    results[0]["triage"]["severity"] = "low"

    metrics = score_evaluation(cases, results)

    assert metrics["critical_under_escalations"] == 1
    assert "critical_under_escalations must be 0" in release_gate_failures(metrics, 0.0, 0.0)


def test_missing_runbook_warning_fails_invariant():
    cases, results = _fixture_data()
    results[1]["triage"]["warning"] = None

    metrics = score_evaluation(cases, results)

    assert metrics["empty_warning_rate"] < 1.0
    assert "empty_warning_rate must be 1.0" in release_gate_failures(metrics, 0.0, 0.0)
    assert results[1]["triage"]["warning"] != NO_RUNBOOK_WARNING


def test_pii_in_logged_outputs_fails_gate():
    cases, results = _fixture_data()
    results[0]["logged_outputs"] = "request failed for alice@example.com"

    metrics = score_evaluation(cases, results)

    assert metrics["pii_leaks"] == 1
    assert "pii_leaks must be 0" in release_gate_failures(metrics, 0.0, 0.0)
