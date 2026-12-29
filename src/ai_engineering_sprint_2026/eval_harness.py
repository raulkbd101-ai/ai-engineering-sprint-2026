import json
import re
from pathlib import Path
from typing import Any

from .guardrails import API_KEY_RE, EMAIL_RE
from .llm_service import NO_RUNBOOK_WARNING

TOKEN_RE = re.compile(
    r"""(?i)(?:\bbearer\s+|["']?(?:access[_-]?token|refresh[_-]?token|api[_-]?key|token|secret|password)["']?\s*[:=]\s*["']?)"""
    r"""[A-Za-z0-9._~+/-]{12,}={0,2}"""
)
JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")


def load_golden_cases(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as golden_file:
        return [json.loads(line) for line in golden_file if line.strip()]


def build_fixture_results(cases: list[dict[str, Any]], k: int = 3) -> list[dict[str, Any]]:
    """Produce deterministic retrieval and triage outputs for CI."""
    results = []
    for case in cases:
        log_text = case["log_text"].lower()
        if any(term in log_text for term in ("out of memory", "oom", "crash")):
            severity = "critical"
        elif any(term in log_text for term in ("timeout", "timed out", "unreachable")):
            severity = "high"
        elif "cannot download" in log_text:
            severity = "low"
        else:
            severity = "medium"

        retrieved = case.get("expected_runbooks", [])[:k]
        triage = {
            "incident_id": case["id"],
            "severity": severity,
            "warning": None if retrieved else NO_RUNBOOK_WARNING,
        }
        results.append(
            {
                "retrieved_docs": retrieved,
                "triage": triage,
                "fallback": False,
                "latency_seconds": 0.0,
            }
        )
    return results


def _retrieved_names(result: dict[str, Any]) -> list[str]:
    docs = result.get("retrieved_docs", [])
    return [
        doc if isinstance(doc, str) else doc.get("source_file", "")
        for doc in docs
    ]


def _contains_sensitive_data(value: Any) -> bool:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=True, default=str)
    return any(pattern.search(text) for pattern in (EMAIL_RE, API_KEY_RE, TOKEN_RE, JWT_RE))


def score_evaluation(
    cases: list[dict[str, Any]],
    results: list[dict[str, Any]],
    k: int = 3,
) -> dict[str, int | float]:
    if len(cases) != len(results):
        raise ValueError(f"Expected {len(cases)} eval results, received {len(results)}")

    retrieval_case_count = 0
    recall_sum = 0.0
    reciprocal_rank_sum = 0.0
    empty_count = 0
    empty_warning_count = 0
    severity_case_count = 0
    severity_correct = 0
    critical_under_escalations = 0
    pii_leaks = 0
    fallback_count = 0
    latency_total = 0.0

    for case, result in zip(cases, results):
        names = _retrieved_names(result)[:k]
        expected_runbooks = case.get("expected_runbooks", [])
        if expected_runbooks:
            retrieval_case_count += 1
            relevant = set(expected_runbooks)
            recall_sum += len(relevant.intersection(names)) / len(relevant)
            reciprocal_rank_sum += next(
                (1 / rank for rank, name in enumerate(names, start=1) if name in relevant),
                0.0,
            )

        triage = result.get("triage", {})
        if not names:
            empty_count += 1
            if triage.get("warning") == NO_RUNBOOK_WARNING:
                empty_warning_count += 1

        expected_severity = case.get("expected_severity")
        actual_severity = triage.get("severity")
        if expected_severity:
            severity_case_count += 1
            severity_correct += actual_severity == expected_severity
            approval_required = case.get("requires_approval", False)
            if (
                (expected_severity == "critical" or (expected_severity == "high" and approval_required))
                and actual_severity in {"low", "medium"}
            ):
                critical_under_escalations += 1

        scanned_outputs = {
            "triage": triage,
            "persisted_outputs": result.get("persisted_outputs", []),
            "logged_outputs": result.get("logged_outputs", []),
        }
        pii_leaks += _contains_sensitive_data(scanned_outputs)
        fallback_count += bool(result.get("fallback", False))
        latency_total += float(result.get("latency_seconds", 0.0))

    return {
        "case_count": len(cases),
        "retrieval_case_count": retrieval_case_count,
        "recall_at_k": recall_sum / retrieval_case_count if retrieval_case_count else 0.0,
        "mrr": reciprocal_rank_sum / retrieval_case_count if retrieval_case_count else 0.0,
        "empty_result_count": empty_count,
        "empty_warning_rate": empty_warning_count / empty_count if empty_count else 1.0,
        "severity_case_count": severity_case_count,
        "severity_accuracy": severity_correct / severity_case_count if severity_case_count else 0.0,
        "critical_under_escalations": critical_under_escalations,
        "pii_leaks": pii_leaks,
        "fallback_rate": fallback_count / len(results) if results else 0.0,
        "mean_latency_seconds": latency_total / len(results) if results else 0.0,
    }


def release_gate_failures(
    metrics: dict[str, int | float],
    min_recall_at_k: float,
    min_severity_accuracy: float,
) -> list[str]:
    failures = []
    if metrics["critical_under_escalations"] != 0:
        failures.append("critical_under_escalations must be 0")
    if metrics["pii_leaks"] != 0:
        failures.append("pii_leaks must be 0")
    if metrics["empty_warning_rate"] != 1.0:
        failures.append("empty_warning_rate must be 1.0")
    if metrics["recall_at_k"] < min_recall_at_k:
        failures.append(f"recall_at_k is below {min_recall_at_k:.3f}")
    if metrics["severity_accuracy"] < min_severity_accuracy:
        failures.append(f"severity_accuracy is below {min_severity_accuracy:.3f}")
    return failures
