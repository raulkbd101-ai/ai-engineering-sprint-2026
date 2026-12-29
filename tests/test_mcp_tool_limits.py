from unittest.mock import Mock

from pydantic import BaseModel, ConfigDict, StrictStr

from src.mcp_server import create_tool_executor
from src.mcp_tool_policy import (
    MCPToolExecutor,
    ToolAccess,
    ToolApproval,
    ToolCallBudget,
    ToolPolicy,
    ToolPrincipal,
    ToolSpec,
)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


class WriteArguments(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    incident_id: StrictStr


def _restricted_executor(handler=None):
    return MCPToolExecutor(
        {
            "resolve_incident": ToolSpec(
                arguments=WriteArguments,
                handler=handler or Mock(return_value={"status": "resolved"}),
                policy=ToolPolicy(
                    access=ToolAccess.RESTRICTED,
                    allowed_roles=frozenset({"approver"}),
                    required_scopes=frozenset({"incident:write"}),
                    approval_required=True,
                    idempotency_required=True,
                    approval_resource_argument="incident_id",
                ),
            )
        }
    )


def test_allow_list_executes_read_only_tool():
    executor = create_tool_executor()

    result = executor.invoke("get_jira_incident", {"ticket_id": "inc-4092"})

    assert result["severity"] == "HIGH"


def test_standalone_mcp_rate_limit_allows_first_12_calls():
    clock = FakeClock()
    executor = create_tool_executor(clock=clock)

    for _ in range(11):
        executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})
    twelfth = executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})

    assert twelfth["severity"] == "HIGH"


def test_standalone_mcp_rate_limit_rejects_13th_call():
    clock = FakeClock()
    executor = create_tool_executor(clock=clock)
    for _ in range(12):
        executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})

    thirteenth = executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})

    assert thirteenth["error"]["code"] == "rate_limit_exceeded"


def test_standalone_mcp_rate_limit_allows_calls_after_window_expires():
    clock = FakeClock()
    executor = create_tool_executor(clock=clock)
    for _ in range(12):
        executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})
    clock.advance(60)

    result = executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})

    assert result["severity"] == "HIGH"


def test_unknown_disallowed_and_invalid_arguments_are_rejected():
    executor = create_tool_executor()

    unknown = executor.invoke("delete_incident", {"ticket_id": "INC-4092"})
    invalid = executor.invoke(
        "get_jira_incident",
        {"ticket_id": "INC-4092", "admin_override": True},
    )

    assert unknown == {
        "error": {"code": "tool_not_allowed", "message": "Tool is not on the allow-list."}
    }
    assert invalid["error"]["code"] == "invalid_arguments"


def test_restricted_tool_requires_scope_approval_and_idempotency():
    handler = Mock(return_value={"status": "resolved"})
    executor = _restricted_executor(handler)
    approver = ToolPrincipal(role="approver", scopes=frozenset({"incident:write"}))
    no_scope = ToolPrincipal(role="approver")

    no_principal = executor.invoke("resolve_incident", {"incident_id": "INC-4092"})
    no_scope_result = executor.invoke(
        "resolve_incident",
        {"incident_id": "INC-4092"},
        principal=no_scope,
    )
    no_approval = executor.invoke(
        "resolve_incident",
        {"incident_id": "INC-4092"},
        principal=approver,
    )
    mismatched_approval = executor.invoke(
        "resolve_incident",
        {"incident_id": "INC-4092"},
        principal=approver,
        approval=ToolApproval("approval-1", "meera", True, "INC-4095"),
        idempotency_key="resolve-mismatch",
    )
    executor.start_turn()
    approved = executor.invoke(
        "resolve_incident",
        {"incident_id": "INC-4092"},
        principal=approver,
        approval=ToolApproval("approval-1", "meera", True, "INC-4092"),
        idempotency_key="resolve-INC-4092",
    )
    executor.start_turn()
    duplicate = executor.invoke(
        "resolve_incident",
        {"incident_id": "INC-4092"},
        principal=approver,
        approval=ToolApproval("approval-1", "meera", True, "INC-4092"),
        idempotency_key="resolve-INC-4092",
    )

    assert no_principal["error"]["code"] == "principal_required"
    assert no_scope_result["error"]["code"] == "scope_required"
    assert no_approval["error"]["code"] == "approval_required"
    assert mismatched_approval["error"]["code"] == "approval_required"
    assert approved == {"status": "resolved"}
    assert duplicate["error"]["code"] == "duplicate_tool_call"
    assert handler.call_count == 1


def test_tool_call_budget_limits_turn_and_run():
    budget = ToolCallBudget(max_calls_per_run=3, max_calls_per_turn=1)
    executor = create_tool_executor(budget)

    assert executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})["severity"] == "HIGH"
    assert executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})["error"]["code"] == (
        "turn_tool_call_limit_exceeded"
    )
    executor.start_turn()
    assert executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})["severity"] == "HIGH"
    executor.start_turn()
    assert executor.invoke("list_tableau_node_health", {"node_name": "node-03"})["node-03"][
        "status"
    ] == "degraded"
    executor.start_turn()
    assert executor.invoke("get_jira_incident", {"ticket_id": "INC-4092"})["error"]["code"] == (
        "run_tool_call_limit_exceeded"
    )


def test_tool_results_redact_pii_and_tokens():
    executor = _restricted_executor(
        Mock(return_value={"message": "alice@example.com token=abcdefghijklmnop"})
    )
    principal = ToolPrincipal(role="approver", scopes=frozenset({"incident:write"}))
    result = executor.invoke(
        "resolve_incident",
        {"incident_id": "INC-4092"},
        principal=principal,
        approval=ToolApproval("approval-2", "meera", True, "INC-4092"),
        idempotency_key="resolve-2",
    )

    assert "alice@example.com" not in result["message"]
    assert "abcdefghijklmnop" not in result["message"]
