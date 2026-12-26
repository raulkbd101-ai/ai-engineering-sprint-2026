# The AI Kitchen: AI Engineering Sprint (Days 1–10)

An incident-triage kitchen built with FastAPI, Gemini, Qdrant, and LangGraph. It accepts incident reports, retrieves matching runbooks, produces structured triage, and pauses high-severity actions for human approval.

## Chapters 1–10 Summary

1. **Front Door & Order Slip** — FastAPI endpoints with Pydantic v2 request and response contracts.
2. **The Chef, Tasting Notes & Backup Burner** — Gemini JSON output, bounded retries with backoff, Langfuse tracing, and deterministic fallback triage.
3. **The Locked Recipe Vault** — Qdrant runbooks with RBAC metadata filters for source system and environment.
4. **Finding the Exact Recipe** — Hybrid RAG combines dense embeddings and BM25 sparse search using reciprocal-rank fusion (RRF).
5. **The Pass & Expediter** — A LangGraph `StateGraph` routes low/medium incidents to auto-resolution and high/critical incidents to review.
6. **The Hold Rail & Sign-Off Stamp** — LangGraph `interrupt()` pauses high-severity workflows; `Command(resume=...)` records the reviewer decision.
7. **The Bound Ledger Across Blackouts** — `AsyncSqliteSaver` persists graph checkpoints by thread. A PostgreSQL saver path is available when its optional package and connection URI are configured.
8. **Outside Suppliers** — An MCP 2.x `MCPServer` exposes read-only mock Jira incident and Tableau node-health tools.
9. **Health Inspection & Opening Night** — Deterministic eval checks exercise PII/budget guardrail helpers and MCP tools; CI runs evals and unit tests. The guardrail helpers are standalone and are not currently wired into the API request path.
10. **The Portable Kitchen-in-a-Box** — Docker packages the API; Compose runs it with Qdrant and persistent storage; GitHub Actions builds and smoke-tests the API container.

## Tools & Tech Stack

| Area | Tools |
| --- | --- |
| API & validation | FastAPI, Pydantic v2, pydantic-settings, Uvicorn |
| LLM & observability | Google Gen AI SDK (Gemini structured output and embeddings), Langfuse |
| Vector search & RAG | Qdrant client, dense embeddings, Qdrant BM25 sparse vectors, RRF |
| Orchestration & checkpointing | LangGraph, `langgraph-checkpoint-sqlite`, `aiosqlite`; PostgreSQL saver is an optional runtime path |
| MCP | MCP Python SDK 2.x (`mcp>=2,<3`), `MCPServer` |
| Testing & evals | pytest, FastAPI/httpx test client, `scripts/run_evals.py` |
| Containers & CI | Docker, Docker Compose, GitHub Actions |

The declared dependencies are in [`pyproject.toml`](pyproject.toml) and [`requirements.txt`](requirements.txt). SQLite is the default checkpoint backend. PostgreSQL support in the lifespan code requires the optional `langgraph-checkpoint-postgres` dependency and `CHECKPOINT_POSTGRES_URI`.

## Diagrams

### Complete system architecture

```mermaid
flowchart TD
    Client["Incident reporter / reviewer"]

    subgraph Runtime["Docker Compose runtime"]
        API["ai-kitchen-api<br/>FastAPI + Uvicorn :8000"]
        API -->|GET /health| Health["Health response"]
        API -->|POST /triage, /agent/start, /agent/resume| Validate["Pydantic v2 request models"]
        Validate --> Direct["/triage route"]
        Validate --> Start["/agent/start route"]
        Validate --> Resume["/agent/resume route"]

        Direct --> Service["Gemini triage service"]
        Start --> Graph["LangGraph StateGraph"]
        Graph --> TriageNode["Triage node"]
        TriageNode --> Service
        Resume --> Command["Command(resume=approval, note)"]
        Command --> ResumeNode["Continue paused workflow"]

        Service --> Key{"Gemini API key set?"}
        Key -->|yes| Retrieval["Retrieve runbooks"]
        Key -->|no| Fallback["Deterministic fallback"]
        Retrieval --> Embed["Gemini query embedding"]
        Embed --> Qdrant["Qdrant hybrid search<br/>dense + BM25, source/env filters, RRF"]
        Qdrant --> Runbooks["Top matching runbooks"]
        Runbooks --> Generate["Gemini structured JSON<br/>schema validation, up to 3 attempts"]
        Generate -->|success| TriageResult["IncidentTriageResponse"]
        Generate -->|retries exhausted| Fallback
        Fallback --> TriageResult

        TriageResult -->|direct response| DirectResult["Triage result"]
        TriageResult -->|agent result| Route{"Severity"}
        Route -->|low / medium| Auto["Auto-resolve"]
        Route -->|high / critical| Interrupt["interrupt()<br/>await human approval"]
        Interrupt --> Pending["Return approval request"]
        Pending --> Client
        Client -->|approval POST| API
        ResumeNode --> Decision{"Approved?"}
        Decision -->|yes| Execute["Record action executed"]
        Decision -->|no| Reject["Record rejection + reviewer note"]
        Auto --> WorkflowResult["Workflow result"]
        Execute --> WorkflowResult
        Reject --> WorkflowResult
        DirectResult --> Client
        WorkflowResult --> Client

        Graph -. "save checkpoint by thread" .-> Checkpoints[("AsyncSqliteSaver<br/>SQLite default")]
        Checkpoints -. "restore paused state" .-> ResumeNode
        Qdrant --> QdrantVolume[("qdrant_storage volume")]
        Checkpoints --> SQLiteMount[("./data bind mount<br/>checkpoints.sqlite")]
    end

    Client -->|incident request| API
    Health --> Client
    Embed -. "embedding request" .-> Gemini["Google Gemini API"]
    Generate -. "generation request" .-> Gemini
    Generate -. "traces generation attempts" .-> Langfuse["Langfuse"]
    Graph -. "optional checkpoint backend" .-> Postgres["PostgreSQL saver"]

    MCPClient["MCP-compatible client"] <-->|"stdio, read-only"| MCP["Standalone MCPServer 2.x<br/>mock Jira + Tableau tools"]
    Eval["scripts/run_evals.py"] --> Guardrails["PII redaction + budget checks"]
    Eval --> ToolChecks["Read-only MCP tool checks"]
    ToolChecks -. "same registered functions" .-> MCP

    subgraph CI["GitHub Actions on pull requests and main pushes"]
        Trigger["Checkout + Python 3.12"] --> Install["Install requirements.txt"]
        Install --> Eval
        Eval --> Tests["pytest"]
        Tests --> Build["docker build"]
        Build --> SmokeRun["docker run API<br/>SQLite at /tmp"]
        SmokeRun --> Smoke["Check /health + /openapi.json"]
        Smoke --> Cleanup["Remove smoke-test container"]
    end
```

MCP is a standalone tool server and is not called by the API or agent graph. The eval script calls the guardrail helpers and MCP tool functions directly. PostgreSQL checkpointing requires the optional `langgraph-checkpoint-postgres` package and `CHECKPOINT_POSTGRES_URI`.

### End-to-end application process

```mermaid
flowchart TD
    Client["Client"] --> API["FastAPI"]
    API --> Validate["Pydantic v2<br/>IncidentRequest validation"]
    Validate -->|POST /triage| Direct["Direct triage route"]
    Validate -->|POST /agent/start| Start["Start workflow"]
    Start --> Graph["LangGraph StateGraph"]
    Graph --> TriageNode["Triage node"]
    Direct --> Service["Triage service"]
    TriageNode --> Service

    Service -->|API key configured| Retrieve["Hybrid runbook retrieval"]
    Retrieve --> Embed["Gemini query embedding"]
    Embed --> Search["Qdrant query"]
    Search --> Filter["RBAC metadata filter<br/>source system + environment"]
    Filter --> Fuse["Dense + BM25 prefetch<br/>RRF fusion"]
    Fuse --> Context["Top runbook matches"]
    Context --> Model["Gemini structured JSON<br/>schema-validated response"]
    Model -->|up to 3 attempts, backoff| Retry["Retry on generation or parse failure"]
    Retry -->|success| Response["IncidentTriageResponse"]
    Retry -->|all attempts fail| Fallback["Deterministic fallback"]
    Service -->|no API key| Fallback
    Fallback --> Response
    Model -. "trace and result" .-> Langfuse["Langfuse observation"]

    Response -->|direct /triage| DirectResult["Return triage"]
    Response -->|agent triage result| Severity{"Severity routing"}
    Severity -->|low / medium| Auto["Auto-resolve"]
    Severity -->|high / critical| Pause["interrupt()<br/>await human approval"]
    Pause -->|interrupt response| Client
    Client -->|"POST /agent/resume<br/>approval payload"| Resume["Command(resume=...)<br/>Resume workflow"]
    Resume --> Review{"Approved?"}
    Review -->|yes| Execute["Record action as executed"]
    Review -->|no| Reject["Record rejection and reviewer note"]
    Auto --> WorkflowResult["Return workflow result"]
    Execute --> WorkflowResult
    Reject --> WorkflowResult
    DirectResult --> Client
    WorkflowResult --> Client
    Graph -. "checkpoint by thread" .-> Ledger[("AsyncSqliteSaver default<br/>PostgreSQL optional")]

    MCPClient["MCP-compatible client"] <-->|"stdio, read-only tools"| MCP["MCPServer 2.x<br/>Mock Jira + Tableau health"]
    Eval["scripts/run_evals.py"] --> Guards["Standalone PII and budget checks"]
    Eval --> ToolFns["Read-only MCP tool functions"]
    ToolFns -. "registered by" .-> MCP
```

MCP is a separately runnable tool provider, not currently invoked by the API or graph. Guardrail checks run in the eval script and are not currently wired into the API request path.

### Container, storage, and CI architecture

```mermaid
flowchart TD
    subgraph Build["Container image"]
        Source["Source + pyproject.toml + requirements.txt"] --> Dockerfile["Dockerfile<br/>Python 3.12"]
        Dockerfile --> Image["ai-kitchen-api image"]
    end

    subgraph Compose["Docker Compose"]
        Image --> API["ai-kitchen-api container<br/>port 8000"]
        API -->|health check /health| Ready["API healthy"]
        API -->|QDRANT_URL| Qdrant["ai-kitchen-qdrant<br/>port 6333"]
        Qdrant -->|healthy dependency before API starts| API
        API -->|./data:/app/data| Checkpoints[("SQLite checkpoints<br/>checkpoints.sqlite")]
        Qdrant -->|named volume| QStorage[("qdrant_storage")]
        API -->|configured API calls| Gemini["Google Gemini API"]
        API -. "configured tracing" .-> Langfuse["Langfuse"]
    end

    subgraph CI["GitHub Actions: pull request and main push"]
        Checkout["Checkout + Python 3.12"] --> Install["Install requirements.txt"]
        Install --> Evals["Run scripts.run_evals"]
        Evals --> Tests["Run pytest"]
        Tests --> CIBuild["docker build"]
        CIBuild --> SmokeRun["docker run API container<br/>SQLite at /tmp"]
        SmokeRun --> Smoke["Poll /health<br/>check /openapi.json"]
        Smoke --> Cleanup["Remove smoke-test container"]
    end
```

Compose persists Qdrant data in a named volume and SQLite checkpoints in the local `data/` bind mount. CI runs evals and tests, builds the image, and smoke-tests the API with `docker run`; it does not start the Compose Qdrant service.

## Reference Guides & Illustrations

- [Days 6–7: LangGraph, HITL, and persistent checkpointing](<docs/Day 6–7 Guide — LangGraph Multi-Step Agent, HITL & Persistent Checkpointing.pdf>)
- [Days 8–9: MCP tools, guardrails, and automated evals](<docs/Day 8-9 Guide - MCP Read-Only Tool Integration, Guardrails & Automated Evals.pdf>)
- [Day 10: Docker, Compose, and CI smoke checks](<docs/Day 10 Guide - Docker, Docker Compose & Automated CI Smoke Checks.pdf>)

Illustrated `comicAIKitchen` chapter spreads are available in Google Drive and in the local [`docs/comicAIKitchen/`](docs/comicAIKitchen/) folder.
