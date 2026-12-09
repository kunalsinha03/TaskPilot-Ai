"""API route definitions for TaskPilot AI."""

import os
from datetime import datetime, timezone
from secrets import token_urlsafe
from typing import List, Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse

from agent.graph import AutonomousAgentRunner
from agent.schemas import (
    ApprovalDecisionRequest,
    ClarificationRequest,
    CreateTaskRequest,
    PipelineStage,
    StepStatus,
    TaskRecord,
    TaskStatus,
    ToolDescriptor,
    ToolTestResult,
)
from api.dependencies import (
    get_agent_runner,
    get_memory_store,
    get_oauth_store,
    get_planner,
    get_settings_store,
    get_task_store,
    get_tool_registry,
)
from config import get_settings
from memory.memory_store import CreateMemoryRequest, MemoryCategory, MemoryRecord, MemoryStore
from memory.oauth_store import OAuthTokenStore
from memory.settings_store import AgentSettingsModel, SettingsStore
from memory.store import TaskStore
from security import redact_secrets, require_api_token
from tools.registry import ToolExecutionError, ToolRegistry

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
async def health_check() -> dict:
    """Return service status and configured integration readiness."""
    settings = get_settings()
    ollama_ready = False if os.environ.get("VERCEL") else get_planner().is_ollama_available()
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.app_env,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "integrations": {
            "gemini": bool(settings.gemini_api_key),
            "ollama": ollama_ready,
            "supabase": bool(settings.supabase_url and settings.supabase_anon_key),
            "ddgs": True,
            "github": bool(settings.github_token),
        },
    }


@router.get("/tools", response_model=List[ToolDescriptor])
async def list_tools(
    registry: ToolRegistry = Depends(get_tool_registry),
) -> List[ToolDescriptor]:
    """Return available tools with configuration and approval status."""
    return registry.list_descriptors()


@router.post("/tools/{tool_name}/test", response_model=ToolTestResult)
async def test_tool_connection(
    tool_name: str,
    registry: ToolRegistry = Depends(get_tool_registry),
) -> ToolTestResult:
    """Execute a live connectivity/capability test for a specific integration."""
    if not tool_name.replace("_", "").isalnum() or len(tool_name) > 50:
        raise HTTPException(status_code=400, detail="Invalid tool name format.")
    try:
        return registry.test_connection(tool_name)
    except ToolExecutionError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/oauth/google/start")
async def start_google_oauth(
    request: Request,
    oauth_store: OAuthTokenStore = Depends(get_oauth_store),
) -> dict:
    """Generate a Google OAuth 2.0 authorization URL for Gmail and Calendar."""
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(
            status_code=400,
            detail="GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set in backend .env first.",
        )

    state = token_urlsafe(24)
    oauth_store.create_state(state)
    redirect_uri = str(request.url_for("google_oauth_callback"))
    params = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(
                [
                    "https://www.googleapis.com/auth/gmail.readonly",
                    "https://www.googleapis.com/auth/gmail.send",
                    "https://www.googleapis.com/auth/calendar.readonly",
                    "https://www.googleapis.com/auth/calendar.events",
                ]
            ),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )
    return {"auth_url": f"https://accounts.google.com/o/oauth2/v2/auth?{params}"}


@router.get("/oauth/google/callback", name="google_oauth_callback")
async def google_oauth_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    oauth_store: OAuthTokenStore = Depends(get_oauth_store),
):
    """Exchange Google OAuth authorization code for server-side tokens."""
    frontend_origin = get_settings().cors_origin_list[0] if get_settings().cors_origin_list else "http://127.0.0.1:5173"
    if error:
        return RedirectResponse(url=f"{frontend_origin}/tools?oauth=error")
    if not code or not state or not oauth_store.consume_state(state):
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state.")

    settings = get_settings()
    redirect_uri = str(request.url_for("google_oauth_callback"))
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.google_client_id,
                    "client_secret": settings.google_client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            resp.raise_for_status()
            oauth_store.save_google_tokens(resp.json())
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"OAuth token exchange failed: {redact_secrets(str(exc))}",
        ) from exc

    return RedirectResponse(url=f"{frontend_origin}/tools?oauth=connected")


@router.get("/tasks", response_model=List[TaskRecord])
async def list_tasks(
    task_status: Optional[TaskStatus] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None, max_length=200),
    store: TaskStore = Depends(get_task_store),
) -> List[TaskRecord]:
    """List recorded tasks ordered newest-first with optional filters."""
    return store.list_tasks(status=task_status, search=search)


@router.post(
    "/tasks",
    response_model=TaskRecord,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_token)],
)
async def create_task(
    payload: CreateTaskRequest,
    background_tasks: BackgroundTasks,
    store: TaskStore = Depends(get_task_store),
    runner: AutonomousAgentRunner = Depends(get_agent_runner),
) -> TaskRecord:
    """Create a task from a natural-language objective and launch autonomous execution."""
    cleaned_objective = payload.objective.strip()
    existing = store.find_active_duplicate(cleaned_objective)
    if existing:
        return existing

    record = TaskRecord(
        objective=cleaned_objective,
        priority=payload.priority,
        status=TaskStatus.PENDING,
        current_stage=PipelineStage.USER_INPUT,
    )
    created = store.create(record)
    store.append_log(created.id, PipelineStage.USER_INPUT.value, "Task submitted by user.")
    if os.environ.get("VERCEL"):
        runner.run_task(created.id)
    else:
        background_tasks.add_task(runner.run_task, created.id)
    return store.get(created.id) or created


@router.get("/tasks/{task_id}", response_model=TaskRecord)
async def get_task(
    task_id: str,
    store: TaskStore = Depends(get_task_store),
) -> TaskRecord:
    """Retrieve full task execution state, steps, logs, and verification."""
    task = store.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    return task


@router.post("/tasks/{task_id}/clarify", response_model=TaskRecord, dependencies=[Depends(require_api_token)])
async def clarify_task(
    task_id: str,
    payload: ClarificationRequest,
    background_tasks: BackgroundTasks,
    store: TaskStore = Depends(get_task_store),
    runner: AutonomousAgentRunner = Depends(get_agent_runner),
) -> TaskRecord:
    """Provide clarification for an ambiguous objective and resume planning."""
    task = store.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")
    if task.status != TaskStatus.AWAITING_CLARIFICATION:
        raise HTTPException(status_code=409, detail="Task is not awaiting clarification.")

    task.clarification_answer = payload.answer.strip()
    task.status = TaskStatus.PLANNING
    store.update(task)
    store.append_log(
        task.id,
        PipelineStage.UNDERSTANDING.value,
        f"Received user clarification: {task.clarification_answer}",
        level="success",
    )
    if os.environ.get("VERCEL"):
        runner.run_task(task.id)
    else:
        background_tasks.add_task(runner.run_task, task.id)
    return store.get(task.id) or task


@router.post("/tasks/{task_id}/approve", response_model=TaskRecord, dependencies=[Depends(require_api_token)])
async def approve_task_step(
    task_id: str,
    decision: ApprovalDecisionRequest,
    background_tasks: BackgroundTasks,
    store: TaskStore = Depends(get_task_store),
    runner: AutonomousAgentRunner = Depends(get_agent_runner),
) -> TaskRecord:
    """Approve or reject a sensitive execution step awaiting human confirmation."""
    task = store.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")

    if task.status != TaskStatus.AWAITING_APPROVAL or not task.pending_approval_step_id:
        raise HTTPException(
            status_code=409,
            detail="Task is not currently awaiting human approval.",
        )

    step = None
    if task.plan:
        step = next((s for s in task.plan.steps if s.id == task.pending_approval_step_id), None)

    if not step:
        raise HTTPException(status_code=409, detail="Pending approval step not found in plan.")

    note_suffix = f" ({decision.note.strip()})" if decision.note and decision.note.strip() else ""
    if decision.approved:
        step.requires_approval = False
        step.approved = True
        step.status = StepStatus.PENDING
        task.pending_approval_step_id = None
        task.status = TaskStatus.EXECUTING
        store.update(task)
        store.append_log(
            task.id,
            PipelineStage.DECISION.value,
            f"Human approved step '{step.title}'{note_suffix}.",
            level="success",
        )
        if os.environ.get("VERCEL"):
            runner.run_task(task.id)
        else:
            background_tasks.add_task(runner.run_task, task.id)
        return store.get(task.id) or task

    step.status = StepStatus.SKIPPED
    task.pending_approval_step_id = None
    task.status = TaskStatus.CANCELLED
    task.final_output = f"Task cancelled by user before executing '{step.title}'."
    store.update(task)
    store.append_log(
        task.id,
        PipelineStage.DECISION.value,
        f"Human rejected step '{step.title}'{note_suffix}. Task cancelled.",
        level="warning",
    )
    return store.get(task.id) or task


@router.post("/tasks/{task_id}/cancel", response_model=TaskRecord, dependencies=[Depends(require_api_token)])
async def cancel_task(
    task_id: str,
    store: TaskStore = Depends(get_task_store),
) -> TaskRecord:
    """Cancel an active or awaiting task."""
    task = store.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail=f"Task '{task_id}' not found.")

    if task.status in {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED}:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot cancel task in terminal status '{task.status.value}'.",
        )

    task.status = TaskStatus.CANCELLED
    task.pending_approval_step_id = None
    task.final_output = "Task was cancelled by user."
    store.update(task)
    store.append_log(task.id, task.current_stage.value, "Task cancelled by user.", level="warning")
    return store.get(task.id) or task


@router.get("/analytics")
async def get_analytics(
    store: TaskStore = Depends(get_task_store),
) -> dict:
    """Return aggregated execution analytics across recorded tasks."""
    return store.get_analytics()


@router.get("/memories", response_model=List[MemoryRecord])
async def list_memories(
    category: Optional[MemoryCategory] = Query(default=None),
    search: Optional[str] = Query(default=None, max_length=200),
    memory_store: MemoryStore = Depends(get_memory_store),
) -> List[MemoryRecord]:
    """List saved AI memories filtered by category or search text."""
    return memory_store.list_memories(category=category, search=search)


@router.post(
    "/memories",
    response_model=MemoryRecord,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_token)],
)
async def create_memory(
    payload: CreateMemoryRequest,
    memory_store: MemoryStore = Depends(get_memory_store),
) -> MemoryRecord:
    """Save a persistent preference, fact, or task context note."""
    record = MemoryRecord(
        title=payload.title.strip(),
        content=payload.content.strip(),
        category=payload.category,
        tags=[t.strip() for t in payload.tags if t.strip()],
    )
    return memory_store.create(record)


@router.delete("/memories/{memory_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_api_token)])
async def delete_memory(
    memory_id: str,
    memory_store: MemoryStore = Depends(get_memory_store),
) -> None:
    """Delete a saved memory item by ID."""
    deleted = memory_store.delete(memory_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Memory '{memory_id}' not found.")


@router.get("/settings", response_model=AgentSettingsModel)
async def get_runtime_settings(
    settings_store: SettingsStore = Depends(get_settings_store),
) -> AgentSettingsModel:
    """Return runtime model, permission, and approval settings."""
    return settings_store.get()


@router.put("/settings", response_model=AgentSettingsModel, dependencies=[Depends(require_api_token)])
async def update_runtime_settings(
    payload: AgentSettingsModel,
    settings_store: SettingsStore = Depends(get_settings_store),
) -> AgentSettingsModel:
    """Update runtime model, permission, and approval settings."""
    return settings_store.update(payload)
