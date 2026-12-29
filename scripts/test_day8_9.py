from ai_engineering_sprint_2026.guardrails import (
    BudgetState,
    GuardrailViolation,
    check_and_scrub_input,
    redact_pii,
    scrub_output,
)
from src.mcp_server import get_jira_incident, list_tableau_node_health, mcp


def test_guardrails() -> None:
    budget = BudgetState()

    cleaned, kinds = check_and_scrub_input(
        "Email ops@example.com or call 404-555-0199 about INC-4092",
        budget,
    )
    assert "ops@example.com" not in cleaned
    assert "404-555-0199" not in cleaned
    assert set(kinds) == {"EMAIL", "PHONE"}
    assert budget.tokens_used > 0

    out_cleaned, out_kinds = scrub_output("Key leak: sk-1234567890abcdefghijklmnop")
    assert "sk-1234567890abcdefghijklmnop" not in out_cleaned
    assert "API_KEY" in out_kinds

    ssn_cleaned, ssn_kinds = redact_pii("SSN 123-45-6789")
    assert ssn_cleaned == "SSN [REDACTED_SSN]"
    assert ssn_kinds == ["SSN"]

    try:
        check_and_scrub_input("x" * 20000, budget)
        raise AssertionError("Expected GuardrailViolation for token cap")
    except GuardrailViolation:
        pass


def test_mcp_tools() -> None:
    assert mcp.name == "ai-kitchen-incident-tools"

    inc = get_jira_incident("inc-4092")
    assert inc["severity"] == "HIGH"

    missing = get_jira_incident("INC-9999")
    assert "error" in missing

    nodes = list_tableau_node_health("node-03")
    assert nodes["node-03"]["status"] == "degraded"


if __name__ == "__main__":
    test_guardrails()
    test_mcp_tools()
    print("OK: Days 8-9 guardrails and MCP tools passed.")