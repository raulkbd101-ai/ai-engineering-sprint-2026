import time
from typing import Callable, Optional

from mcp.server.mcpserver import MCPServer

from src.mcp_tool_policy import (
    JiraIncidentArguments,
    MCPToolExecutor,
    RollingWindowToolCallBudget,
    TableauNodeHealthArguments,
    ToolAccess,
    ToolCallBudget,
    ToolPolicy,
    ToolSpec,
)

mcp = MCPServer("ai-kitchen-incident-tools")

MOCK_JIRA_TICKETS = {
    "INC-4092": {
        "key": "INC-4092",
        "summary": "Tableau Backgrounder OOM on node-03",
        "severity": "HIGH",
        "status": "Investigating",
        "owner": "bi-platform-sre",
        "service": "tableau",
    },
    "INC-4095": {
        "key": "INC-4095",
        "summary": "Looker query queue timeout on prod cluster",
        "severity": "CRITICAL",
        "status": "Awaiting Approval",
        "owner": "bi-platform-sre",
        "service": "looker",
    },
}

MOCK_TABLEAU_NODES = {
    "node-01": {"status": "healthy", "memory_pct": 54, "active_jobs": 3},
    "node-03": {"status": "degraded", "memory_pct": 96, "active_jobs": 14},
}


def _lookup_jira_incident(arguments: JiraIncidentArguments) -> dict:
    ticket_id = arguments.ticket_id
    ticket = MOCK_JIRA_TICKETS.get(ticket_id.upper())
    if not ticket:
        return {"error": f"Ticket {ticket_id} not found"}
    return ticket


def _lookup_tableau_node_health(arguments: TableauNodeHealthArguments) -> dict:
    node_name = arguments.node_name
    if node_name:
        node = MOCK_TABLEAU_NODES.get(node_name.lower())
        if not node:
            return {"error": f"Node {node_name} not found"}
        return {node_name.lower(): node}
    return MOCK_TABLEAU_NODES


TOOL_SPECS = {
    "get_jira_incident": ToolSpec(
        arguments=JiraIncidentArguments,
        handler=_lookup_jira_incident,
        policy=ToolPolicy(access=ToolAccess.READ_ONLY),
    ),
    "list_tableau_node_health": ToolSpec(
        arguments=TableauNodeHealthArguments,
        handler=_lookup_tableau_node_health,
        policy=ToolPolicy(access=ToolAccess.READ_ONLY),
    ),
}


def create_tool_executor(
    budget: ToolCallBudget | RollingWindowToolCallBudget | None = None,
    *,
    clock: Callable[[], float] = time.monotonic,
) -> MCPToolExecutor:
    return MCPToolExecutor(
        TOOL_SPECS,
        budget=budget or RollingWindowToolCallBudget(clock=clock),
    )


_tool_executor = create_tool_executor()


@mcp.tool()
def get_jira_incident(ticket_id: str) -> dict:
    """Fetch read-only details for a mock Jira incident ticket."""
    return _tool_executor.invoke("get_jira_incident", {"ticket_id": ticket_id})


@mcp.tool()
def list_tableau_node_health(node_name: Optional[str] = None) -> dict:
    """Return read-only health metrics for Tableau Server nodes."""
    return _tool_executor.invoke("list_tableau_node_health", {"node_name": node_name})


if __name__ == "__main__":
    mcp.run(transport="stdio")