import sys
from ai_engineering_sprint_2026.guardrails import (
    BudgetState,
    GuardrailViolation,
    check_and_scrub_input,
    scrub_output,
)
from src.mcp_server import get_jira_incident, list_tableau_node_health, mcp


def run() -> int:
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

    if failures:
        for err in failures:
            print(f"[FAIL] {err}")
        return 1

    print("PASS: Day 10 golden evals succeeded (guardrails + MCP 2.x tools).")
    return 0


if __name__ == "__main__":
    sys.exit(run())