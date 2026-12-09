"""Tests for LangGraph autonomous pipeline, retry recovery, human approval, and API routes."""

from fastapi.testclient import TestClient

from agent.graph import AutonomousAgentRunner
from agent.planner import GeminiPlanner
from agent.schemas import ExecutionStep, TaskPlan, TaskStatus, VerificationResult
from api.dependencies import get_agent_runner, get_task_store, get_tool_registry
from config import Settings
from main import app
from memory.store import TaskStore
from tools.registry import RegisteredTool, ToolExecutionError, ToolRegistry


class StubPlanner(GeminiPlanner):
    """Deterministic test double returning a multi-step plan with a sensitive step."""

    def __init__(self):
        super().__init__(settings=Settings(gemini_api_key=""))

    def create_plan(self, objective, priority, available_tools, **_kwargs):
        return TaskPlan(
            intent="research_and_notify",
            objective_summary=f"Execute: {objective}",
            complexity="moderate",
            selected_tools=["flaky_lookup", "sensitive_notify"],
            steps=[
                ExecutionStep(
                    id="step-1",
                    title="Fetch data with retry",
                    description="Retrieve source data safely.",
                    tool_name="flaky_lookup",
                    tool_input={"query": objective},
                    requires_approval=False,
                    max_retries=2,
                ),
                ExecutionStep(
                    id="step-2",
                    title="Send external update",
                    description="Deliver final brief externally.",
                    tool_name="sensitive_notify",
                    tool_input={"message": "ready"},
                    requires_approval=True,
                    depends_on=["step-1"],
                ),
            ],
        )

    def verify_and_summarize(self, objective, plan):
        return (
            VerificationResult(
                passed=True,
                confidence=0.95,
                summary="Both steps completed and verified.",
                issues=[],
            ),
            "Verified autonomous completion.",
        )


def _build_test_deps():
    store = TaskStore(storage_path=None)
    registry = ToolRegistry(settings=Settings())

    attempts = {"count": 0}

    def flaky_handler(tool_input, _settings):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise ToolExecutionError("Transient upstream timeout", retryable=True)
        return {"fetched": tool_input.get("query"), "attempt": attempts["count"]}

    def notify_handler(tool_input, _settings):
        return {"delivered": True, "message": tool_input.get("message")}

    registry.register_custom(
        RegisteredTool(
            name="flaky_lookup",
            display_name="Flaky Lookup",
            category="Test",
            description="Succeeds on retry.",
            requires_approval=False,
            env_vars=[],
            has_credentials=lambda _s: True,
            handler=flaky_handler,
        )
    )
    registry.register_custom(
        RegisteredTool(
            name="sensitive_notify",
            display_name="Sensitive Notify",
            category="Test",
            description="Requires human approval.",
            requires_approval=True,
            env_vars=[],
            has_credentials=lambda _s: True,
            handler=notify_handler,
        )
    )

    runner = AutonomousAgentRunner(store=store, registry=registry, planner=StubPlanner())
    return store, registry, runner


def test_tools_endpoint_lists_registry():
    client = TestClient(app)
    resp = client.get("/api/tools")
    assert resp.status_code == 200
    tools = resp.json()
    names = {t["name"] for t in tools}
    assert {"gemini_reasoning", "web_search", "browser_automation", "gmail", "google_calendar", "github"} <= names
    gmail = next(t for t in tools if t["name"] == "gmail")
    assert gmail["requires_approval"] is True


def test_unconfigured_gemini_fails_honestly():
    store = TaskStore(storage_path=None)
    registry = ToolRegistry(settings=Settings(gemini_api_key=""))
    planner = GeminiPlanner(settings=Settings(gemini_api_key=""))
    runner = AutonomousAgentRunner(store=store, registry=registry, planner=planner)

    app.dependency_overrides[get_task_store] = lambda: store
    app.dependency_overrides[get_tool_registry] = lambda: registry
    app.dependency_overrides[get_agent_runner] = lambda: runner

    try:
        client = TestClient(app)
        create_resp = client.post(
            "/api/tasks",
            json={"objective": "Summarize recent GitHub issues", "priority": "high"},
        )
        assert create_resp.status_code == 201
        task_id = create_resp.json()["id"]

        detail = client.get(f"/api/tasks/{task_id}").json()
        assert detail["status"] == TaskStatus.FAILED.value
        assert "GEMINI_API_KEY" in detail["error"]
    finally:
        app.dependency_overrides.clear()


def test_autonomous_pipeline_retry_approval_and_verification():
    store, registry, runner = _build_test_deps()
    app.dependency_overrides[get_task_store] = lambda: store
    app.dependency_overrides[get_tool_registry] = lambda: registry
    app.dependency_overrides[get_agent_runner] = lambda: runner

    try:
        client = TestClient(app)
        create_resp = client.post(
            "/api/tasks",
            json={"objective": "Compile weekly brief", "priority": "normal"},
        )
        assert create_resp.status_code == 201
        task_id = create_resp.json()["id"]

        paused = client.get(f"/api/tasks/{task_id}").json()
        assert paused["status"] == TaskStatus.AWAITING_APPROVAL.value
        assert paused["pending_approval_step_id"] == "step-2"
        assert paused["plan"]["steps"][0]["attempts"] == 2
        assert paused["plan"]["steps"][0]["status"] == "completed"

        approve_resp = client.post(
            f"/api/tasks/{task_id}/approve",
            json={"approved": True, "note": "Looks good"},
        )
        assert approve_resp.status_code == 200

        finished = client.get(f"/api/tasks/{task_id}").json()
        assert finished["status"] == TaskStatus.COMPLETED.value
        assert finished["verification"]["passed"] is True
        assert finished["final_output"] == "Verified autonomous completion."

        analytics = client.get("/api/analytics").json()
        assert analytics["total_tasks"] == 1
        assert analytics["completed_tasks"] == 1
        assert analytics["success_rate"] == 100.0
    finally:
        app.dependency_overrides.clear()


def test_human_rejection_cancels_task():
    store, registry, runner = _build_test_deps()
    app.dependency_overrides[get_task_store] = lambda: store
    app.dependency_overrides[get_tool_registry] = lambda: registry
    app.dependency_overrides[get_agent_runner] = lambda: runner

    try:
        client = TestClient(app)
        task_id = client.post(
            "/api/tasks",
            json={"objective": "Send message", "priority": "low"},
        ).json()["id"]

        reject_resp = client.post(
            f"/api/tasks/{task_id}/approve",
            json={"approved": False, "note": "Hold off"},
        )
        assert reject_resp.status_code == 200
        assert reject_resp.json()["status"] == TaskStatus.CANCELLED.value
    finally:
        app.dependency_overrides.clear()
