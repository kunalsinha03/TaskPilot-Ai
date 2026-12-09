"""Regression tests for audit findings: input validation, dependency cycles, GitHub sanitization, and approval policy."""

import pytest
from fastapi.testclient import TestClient

from agent.graph import AutonomousAgentRunner
from agent.planner import GeminiPlanner
from agent.schemas import ExecutionStep, TaskPlan, TaskStatus
from api.dependencies import get_agent_runner, get_settings_store, get_task_store, get_tool_registry
from config import Settings
from main import app
from memory.settings_store import AgentSettingsModel, SettingsStore
from memory.store import TaskStore
from tools.registry import RegisteredTool, ToolExecutionError, ToolRegistry


class CyclicPlanPlanner(GeminiPlanner):
    def __init__(self):
        super().__init__(settings=Settings(gemini_api_key=""))

    def create_plan(self, objective, priority, available_tools, **_kwargs):
        return TaskPlan(
            intent="cyclic",
            objective_summary="Cyclic dependency test",
            complexity="moderate",
            selected_tools=["echo"],
            steps=[
                ExecutionStep(
                    id="step-1",
                    title="Blocked step",
                    description="Depends on missing step.",
                    tool_name="echo",
                    depends_on=["step-missing"],
                )
            ],
        )


def test_whitespace_validation_rejected():
    client = TestClient(app)
    resp_task = client.post("/api/tasks", json={"objective": "   ", "priority": "normal"})
    assert resp_task.status_code == 422

    resp_mem = client.post(
        "/api/memories",
        json={"title": "  ", "content": "  ", "category": "preference"},
    )
    assert resp_mem.status_code == 422


def test_unsatisfied_dependencies_fail_verification():
    store = TaskStore(storage_path=None)
    registry = ToolRegistry(settings=Settings())
    registry.register_custom(
        RegisteredTool(
            name="echo",
            display_name="Echo",
            category="Test",
            description="Echo",
            requires_approval=False,
            env_vars=[],
            has_credentials=lambda _s: True,
            handler=lambda inp, _s: inp,
        )
    )
    runner = AutonomousAgentRunner(store=store, registry=registry, planner=CyclicPlanPlanner())

    app.dependency_overrides[get_task_store] = lambda: store
    app.dependency_overrides[get_tool_registry] = lambda: registry
    app.dependency_overrides[get_agent_runner] = lambda: runner
    try:
        client = TestClient(app)
        created = client.post("/api/tasks", json={"objective": "Test cycle", "priority": "low"}).json()
        detail = client.get(f"/api/tasks/{created['id']}").json()
        assert detail["status"] == TaskStatus.FAILED.value
        assert detail["verification"]["passed"] is False
        assert detail["plan"]["steps"][0]["status"] == "failed"
    finally:
        app.dependency_overrides.clear()


def test_github_repo_sanitization_blocks_traversal():
    registry = ToolRegistry(settings=Settings())
    for bad_repo in ["owner/repo/../users", "owner/repo?x=1", "justowner", "../etc/passwd"]:
        with pytest.raises(ToolExecutionError):
            registry.execute("github", {"repo": bad_repo})


def test_runtime_approval_override_respected():
    store = TaskStore(storage_path=None)
    settings_store = SettingsStore(storage_path=None)
    settings_store.update(AgentSettingsModel(require_approval_for_external_writes=False))
    registry = ToolRegistry(settings=Settings(), settings_store=settings_store)
    registry.register_custom(
        RegisteredTool(
            name="sensitive_tool",
            display_name="Sensitive",
            category="Test",
            description="Sensitive",
            requires_approval=True,
            env_vars=[],
            has_credentials=lambda _s: True,
            handler=lambda _inp, _s: {"ok": True},
        )
    )

    class SensitivePlanner(GeminiPlanner):
        def __init__(self):
            super().__init__(settings=Settings(gemini_api_key=""))

        def create_plan(self, objective, priority, available_tools, **_kwargs):
            return TaskPlan(
                intent="sensitive",
                objective_summary="Auto-approved when policy disabled",
                complexity="simple",
                selected_tools=["sensitive_tool"],
                steps=[
                    ExecutionStep(
                        id="step-1",
                        title="Run sensitive",
                        description="Runs without pause when policy disabled",
                        tool_name="sensitive_tool",
                        requires_approval=True,
                    )
                ],
            )

    runner = AutonomousAgentRunner(
        store=store,
        registry=registry,
        planner=SensitivePlanner(),
        settings_store=settings_store,
    )
    app.dependency_overrides[get_task_store] = lambda: store
    app.dependency_overrides[get_tool_registry] = lambda: registry
    app.dependency_overrides[get_settings_store] = lambda: settings_store
    app.dependency_overrides[get_agent_runner] = lambda: runner
    try:
        client = TestClient(app)
        created = client.post("/api/tasks", json={"objective": "Run sensitive", "priority": "normal"}).json()
        detail = client.get(f"/api/tasks/{created['id']}").json()
        assert detail["status"] == TaskStatus.COMPLETED.value
    finally:
        app.dependency_overrides.clear()
