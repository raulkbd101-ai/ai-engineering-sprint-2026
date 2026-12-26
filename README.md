# ai-engineering-sprint-2026
ai-engineering-sprint-2026

flowchart LR
    Client["Client / SRE"] --> API["FastAPI + Pydantic v2"]
    API --> GuardIn["Input Guardrails<br/>(PII + Budget)"]
    GuardIn --> Agent["LangGraph StateGraph"]

    Agent <--> Qdrant[("Qdrant<br/>Hybrid RAG + RBAC")]
    Agent <--> MCP["MCPServer (SDK 2.x)<br/>Jira & Tableau (Read-Only)"]
    Agent <--> Ledger[("SQLite / Postgres<br/>Checkpointer")]

    Agent --> Router{"Severity"}
    Router -->|LOW / MED| Auto["Auto-Resolve"]
    Router -->|HIGH / CRIT| HITL["interrupt() -> Command(resume)"]
    Auto --> GuardOut["Output PII Guardrail"]
    HITL --> GuardOut
    GuardOut --> Client
