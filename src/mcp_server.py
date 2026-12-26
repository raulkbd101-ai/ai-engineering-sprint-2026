from typing import Optional
from mcp.server.mcpserver import MCPServer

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


@mcp.tool()
def get_jira_incident(ticket_id: str) -> dict:
    """Fetch read-only details for a mock Jira incident ticket."""
    ticket = MOCK_JIRA_TICKETS.get(ticket_id.upper())
    if not ticket:
        return {"error": f"Ticket {ticket_id} not found"}
    return ticket


@mcp.tool()
def list_tableau_node_health(node_name: Optional[str] = None) -> dict:
    """Return read-only health metrics for Tableau Server nodes."""
    if node_name:
        node = MOCK_TABLEAU_NODES.get(node_name.lower())
        if not node:
            return {"error": f"Node {node_name} not found"}
        return {node_name.lower(): node}
    return MOCK_TABLEAU_NODES


if __name__ == "__main__":
    mcp.run(transport="stdio")