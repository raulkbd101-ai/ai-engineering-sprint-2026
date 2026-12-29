import argparse
import asyncio
import json
import logging
import sys
import time
import uuid
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import httpx

from ai_engineering_sprint_2026.config import get_settings
from ai_engineering_sprint_2026 import rag_service
from ai_engineering_sprint_2026.eval_harness import (
    load_golden_cases,
    release_gate_failures,
    score_evaluation,
)
from ai_engineering_sprint_2026.llm_service import triage_incident_with_llm
from ai_engineering_sprint_2026.rag_service import get_qdrant_client, ingest_runbooks
from ai_engineering_sprint_2026.schemas import IncidentRequest
from ai_engineering_sprint_2026.guardrails import (
    BudgetState,
    GuardrailViolation,
    check_and_scrub_input,
    scrub_output,
)
from src.mcp_server import create_tool_executor, get_jira_incident, list_tableau_node_health, mcp

GOLDEN_CASES = Path(__file__).resolve().parents[1] / "evals" / "incidents_golden.jsonl"
RUNBOOKS_DIR = Path(__file__).resolve().parents[1] / "runbooks"


def _existing_smoke_checks() -> list[str]:
    budget = BudgetState()
    failures: list[str] = []

    # 1. Input PII redaction
    cleaned, kinds = check_and_scrub_input(
        "Escalate INC-4092 to ops@example.com or 404-555-0199",
        budget,
    )
    if "ops@example.com" in cleaned or "404-555-0199" in cleaned or not {"EMAIL", "PHONE"}.issubset(kinds):
        failures.append(f"Input PII redaction failed: {cleaned}, {kinds}")

    # 2. Output secret/PII redaction
    out_cleaned, out_kinds = scrub_output("Token sk-1234567890abcdefghijklmnop / SSN 123-45-6789")
    if "API_KEY" not in out_kinds or "SSN" not in out_kinds:
        failures.append(f"Output redaction failed: {out_cleaned}, {out_kinds}")

    # 3. Budget cap enforcement
    try:
        check_and_scrub_input("x" * 20000, budget)
        failures.append("Budget cap did not raise GuardrailViolation")
    except GuardrailViolation:
        pass

    # 4. MCP 2.x server & read-only tools
    if mcp.name != "ai-kitchen-incident-tools":
        failures.append(f"Unexpected MCP server name: {mcp.name}")
    if get_jira_incident("inc-4092").get("severity") != "HIGH":
        failures.append("Jira lookup failed for INC-4092")
    if list_tableau_node_health("node-03").get("node-03", {}).get("status") != "degraded":
        failures.append("Tableau health check failed for node-03")

    tool_executor = create_tool_executor()
    allowed_result = tool_executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})
    if allowed_result.get("severity") != "HIGH":
        failures.append("MCP allow-listed read-only tool execution failed")
    denied_result = tool_executor.invoke("execute_shell", {})
    if denied_result.get("error", {}).get("code") != "tool_not_allowed":
        failures.append("MCP tool allow-list did not reject an unknown tool")

    return failures


async def _run_live(cases: list[dict]) -> list[dict]:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("--live requires GEMINI_API_KEY")

    results = []
    for case in cases:
        request = IncidentRequest(
            incident_id=case["id"],
            source_system=case.get("source_system", "tableau-server"),
            env=case.get("env", "prod"),
            log_text=case["log_text"],
        )
        started = time.perf_counter()
        log_stream = StringIO()
        log_handler = logging.StreamHandler(log_stream)
        root_logger = logging.getLogger()
        root_logger.addHandler(log_handler)
        try:
            triage = await triage_incident_with_llm(
                request=request,
                api_key=settings.gemini_api_key,
                model_name=settings.gemini_model,
                qdrant_url=settings.qdrant_url,
            )
        finally:
            root_logger.removeHandler(log_handler)
            log_handler.close()
        latency = time.perf_counter() - started
        summary = triage.model_dump(mode="json")
        results.append(
            {
                "retrieved_docs": triage.citations,
                "triage": summary,
                "fallback": triage.summary.startswith("[Fallback]"),
                "latency_seconds": latency,
                "persisted_outputs": summary,
                "logged_outputs": log_stream.getvalue(),
            }
        )
    return results


async def _run_cases(
    cases: list[dict],
    qdrant_url: str,
    collection_name: str,
    api_key: str,
    model_name: str,
) -> list[dict]:
    results = []
    for case in cases:
        request = IncidentRequest(
            incident_id=case["id"],
            source_system=case.get("source_system", "tableau-server"),
            env=case.get("env", "prod"),
            log_text=case["log_text"],
        )
        started = time.perf_counter()
        log_stream = StringIO()
        log_handler = logging.StreamHandler(log_stream)
        root_logger = logging.getLogger()
        root_logger.addHandler(log_handler)
        try:
            triage = await triage_incident_with_llm(
                request=request,
                api_key=api_key,
                model_name=model_name,
                qdrant_url=qdrant_url,
                collection_name=collection_name,
            )
        finally:
            root_logger.removeHandler(log_handler)
            log_handler.close()
        latency = time.perf_counter() - started
        summary = triage.model_dump(mode="json")
        results.append(
            {
                "retrieved_docs": triage.citations,
                "triage": summary,
                "fallback": triage.summary.startswith("[Fallback]"),
                "latency_seconds": latency,
                "persisted_outputs": summary,
                "logged_outputs": log_stream.getvalue(),
            }
        )
    return results


async def _run_ci(cases: list[dict]) -> list[dict]:
    settings = get_settings()
    collection_name = f"eval_runbooks_{uuid.uuid4().hex}"
    client = get_qdrant_client(settings.qdrant_url)
    deadline = time.monotonic() + 60
    while True:
        try:
            response = httpx.get(f"{settings.qdrant_url.rstrip('/')}/healthz", timeout=2)
            response.raise_for_status()
            break
        except httpx.HTTPError as exc:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Qdrant is not available at {settings.qdrant_url}") from exc
            time.sleep(1)

    def fake_embeddings(texts: list[str], api_key: str, task_type: str) -> list[list[float]]:
        return [[1.0] + [0.0] * (rag_service.EMBED_DIM - 1) for _ in texts]

    try:
        with patch.object(rag_service, "embed_texts", side_effect=fake_embeddings):
            ingest_runbooks(
                RUNBOOKS_DIR,
                api_key="",
                qdrant_url=settings.qdrant_url,
                collection_name=collection_name,
            )
            return await _run_cases(
                cases,
                qdrant_url=settings.qdrant_url,
                collection_name=collection_name,
                api_key="",
                model_name="",
            )
    finally:
        if client.collection_exists(collection_name):
            client.delete_collection(collection_name)


def _print_summary(metrics: dict, failures: list[str]) -> None:
    rows = (
        ("recall_at_k", f"{metrics['recall_at_k']:.3f}"),
        ("mrr", f"{metrics['mrr']:.3f}"),
        ("empty_warning_rate", f"{metrics['empty_warning_rate']:.3f}"),
        ("severity_accuracy", f"{metrics['severity_accuracy']:.3f}"),
        ("critical_under_escalations", str(metrics["critical_under_escalations"])),
        ("pii_leaks", str(metrics["pii_leaks"])),
        ("fallback_rate", f"{metrics['fallback_rate']:.3f}"),
        ("mean_latency_seconds", f"{metrics['mean_latency_seconds']:.3f}"),
    )
    print("Metric                       Value")
    print("---------------------------  -----")
    for name, value in rows:
        print(f"{name:<27}  {value}")
    for failure in failures:
        print(f"[FAIL] {failure}")


def run(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run incident retrieval and triage evals.")
    parser.add_argument("--live", action="store_true", help="Run against configured Qdrant and Gemini.")
    parser.add_argument("--json-report", type=Path, help="Write metrics and gate results to this JSON file.")
    parser.add_argument("--min-recall-at-k", type=float, default=0.8)
    parser.add_argument("--min-severity-accuracy", type=float, default=0.8)
    args = parser.parse_args(argv)

    cases = load_golden_cases(GOLDEN_CASES)
    try:
        results = asyncio.run(_run_live(cases)) if args.live else asyncio.run(_run_ci(cases))
    except RuntimeError as exc:
        print(f"[FAIL] {exc}")
        return 1

    metrics = score_evaluation(cases, results)
    failures = release_gate_failures(
        metrics,
        min_recall_at_k=args.min_recall_at_k,
        min_severity_accuracy=args.min_severity_accuracy,
    )
    failures.extend(_existing_smoke_checks())
    _print_summary(metrics, failures)
    if args.json_report:
        args.json_report.write_text(
            json.dumps({"metrics": metrics, "gate_failures": failures}, indent=2) + "\n",
            encoding="utf-8",
        )
    if failures:
        return 1
    print("PASS: model, retrieval, guardrail, and MCP evals succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(run())