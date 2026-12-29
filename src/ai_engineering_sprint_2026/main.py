from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command
from pydantic import BaseModel

from .agent_graph import build_incident_graph
from .auth import User, require_role
from .config import get_settings
from .llm_service import triage_incident_with_llm
from .schemas import IncidentRequest, IncidentTriageResponse


class ApprovalRequest(BaseModel):
    incident_id: str
    approved: bool
    note: str = ""


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    backend = settings.checkpoint_backend.lower().strip()

    if backend == "postgres":
        if not settings.checkpoint_postgres_uri:
            raise ValueError(
                "CHECKPOINT_POSTGRES_URI must be set when CHECKPOINT_BACKEND=postgres"
            )
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        async with AsyncPostgresSaver.from_conn_string(
            settings.checkpoint_postgres_uri
        ) as saver:
            await saver.setup()
            app.state.graph = build_incident_graph(checkpointer=saver)
            yield
    else:
        db_path = Path(settings.checkpoint_sqlite_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(str(db_path)) as saver:
            await saver.setup()
            app.state.graph = build_incident_graph(checkpointer=saver)
            yield


app = FastAPI(
    title="AI Incident Triage Platform",
    version="0.2.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.post("/triage", response_model=IncidentTriageResponse)
async def triage_incident(request: IncidentRequest):
    settings = get_settings()
    return await triage_incident_with_llm(
        request=request,
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
        qdrant_url=settings.qdrant_url,
    )


@app.post("/agent/start")
async def start_agent_workflow(
    request: IncidentRequest,
    http_request: Request,
    user: User = Depends(require_role("responder", "approver")),
):
    settings = get_settings()
    config = {"configurable": {"thread_id": request.incident_id}}
    graph = getattr(http_request.app.state, "graph", None) or build_incident_graph()

    if (await graph.aget_state(config)).values:
        raise HTTPException(status_code=409, detail="Incident already exists")

    result = await graph.ainvoke(
        {
            "raised_by": user.name,
            "request": request.model_dump(mode="json"),
            "model_name": settings.gemini_model,
            "qdrant_url": settings.qdrant_url,
        },
        config=config,
    )

    if "__interrupt__" in result:
        payload = result["__interrupt__"][0].value
        return {
            "status": "awaiting_approval",
            "thread_id": request.incident_id,
            "interrupt": payload,
            "triage": result.get("triage"),
        }

    return {
        "status": result.get("final_status", "completed"),
        "thread_id": request.incident_id,
        "triage": result.get("triage"),
        "execution_log": result.get("execution_log"),
    }


@app.post("/agent/resume")
async def resume_agent_workflow(
    approval: ApprovalRequest,
    http_request: Request,
    user: User = Depends(require_role("approver")),
):
    config = {"configurable": {"thread_id": approval.incident_id}}
    graph = getattr(http_request.app.state, "graph", None) or build_incident_graph()

    snapshot = await graph.aget_state(config)
    if not snapshot.values:
        raise HTTPException(status_code=404, detail="Incident not found")
    if not snapshot.next:
        raise HTTPException(status_code=409, detail="Incident is not awaiting approval")
    raised_by = snapshot.values.get("raised_by")
    if raised_by in (None, user.name):
        raise HTTPException(status_code=403, detail="A second person must approve")

    result = await graph.ainvoke(
        Command(
            resume={
                "approved": approval.approved,
                "note": approval.note,
                "decided_by": user.name,
            }
        ),
        config=config,
    )
    return {
        "status": result.get("final_status"),
        "thread_id": approval.incident_id,
        "approval_status": result.get("approval_status"),
        "reviewer_note": result.get("reviewer_note"),
        "raised_by": result.get("raised_by"),
        "decided_by": result.get("decided_by"),
        "decided_at": result.get("decided_at"),
        "execution_log": result.get("execution_log"),
    }