"""Tests for AI Memory CRUD, automatic memory retrieval/saving, and Settings enforcement."""

from fastapi.testclient import TestClient

from agent.graph import AutonomousAgentRunner
from agent.planner import GeminiPlanner
from agent.schemas import ExecutionStep, TaskPlan, VerificationResult
from api.dependencies import (
    get_agent_runner,
    get_memory_store,
    get_settings_store,
    get_task_store,
    get_tool_registry,
)
from config import Settings
from main import app
from memory.memory_store import MemoryStore
from memory.settings_store import SettingsStore
from memory.store import TaskStore
from tools.registry import RegisteredTool, ToolExecutionError, ToolRegistry


class MemoryCapturingPlanner(GeminiPlanner):
    def __init__(self):
        super().__init__(settings=Settings(gemini_api_key=""))
        self.received_memories = []

    def create_plan(self, objective, priority, available_tools, memory_context=None, **_kwargs):
        self.received_memories = memory_context or []
        return TaskPlan(
            intent="summarize_context",
            objective_summary="Verified summary with memory",
            complexity="simple",
            selected_tools=["echo_tool"],
            steps=[
                ExecutionStep(
                    id="step-1",
                    title="Run echo tool",
                    description="Produce summary output.",
                    tool_name="echo_tool",
                    tool_input={"text": objective},
                )
            ],
        )

    def verify_and_summarize(self, objective, plan):
        return (
            VerificationResult(
                passed=True,
                confidence=0.98,
                summary="Verified with memory.",
                issues=[],
            ),
            "Completed using saved user formatting preferences.",
        )


def test_memory_crud_and_search():
    memory_store = MemoryStore(storage_path=None)
    app.dependency_overrides[get_memory_store] = lambda: memory_store

    try:
        client = TestClient(app)
        created = client.post(
            "/api/memories",
            json={
                "title": "Brief Format",
                "content": "Use concise bullet points for weekly reports.",
                "category": "preference",
                "tags": ["reporting", "bullets"],
            },
        )
        assert created.status_code == 201
        mem_id = created.json()["id"]

        listed = client.get("/api/memories", params={"category": "preference", "search": "weekly"})
        assert listed.status_code == 200
        assert len(listed.json()) == 1
        assert listed.json()[0]["id"] == mem_id

        deleted = client.delete(f"/api/memories/{mem_id}")
        assert deleted.status_code == 204
        assert client.get("/api/memories").json() == []
    finally:
        app.dependency_overrides.clear()


def test_agent_retrieves_and_saves_memories():
    task_store = TaskStore(storage_path=None)
    memory_store = MemoryStore(storage_path=None)
    settings_store = SettingsStore(storage_path=None)
    registry = ToolRegistry(settings=Settings(), settings_store=settings_store)
    registry.register_custom(
        RegisteredTool(
            name="echo_tool",
            display_name="Echo",
            category="Test",
            description="Echoes input.",
            requires_approval=False,
            env_vars=[],
            has_credentials=lambda _s: True,
            handler=lambda inp, _s: {"echo": inp.get("text")},
        )
    )
    planner = MemoryCapturingPlanner()
    runner = AutonomousAgentRunner(
        store=task_store,
        registry=registry,
        planner=planner,
        memory_store=memory_store,
        settings_store=settings_store,
    )

    app.dependency_overrides[get_task_store] = lambda: task_store
    app.dependency_overrides[get_memory_store] = lambda: memory_store
    app.dependency_overrides[get_settings_store] = lambda: settings_store
    app.dependency_overrides[get_tool_registry] = lambda: registry
    app.dependency_overrides[get_agent_runner] = lambda: runner

    try:
        client = TestClient(app)
        client.post(
            "/api/memories",
            json={
                "title": "GitHub Report Style",
                "content": "Always include star count when reporting GitHub repos.",
                "category": "preference",
                "tags": ["github"],
            },
        )

        resp = client.post(
            "/api/tasks",
            json={"objective": "Prepare a GitHub repo report", "priority": "normal"},
        )
        assert resp.status_code == 201
        task_id = resp.json()["id"]

        assert len(planner.received_memories) == 1
        assert planner.received_memories[0]["title"] == "GitHub Report Style"

        memories = client.get("/api/memories", params={"category": "execution_summary"}).json()
        assert len(memories) == 1
        assert memories[0]["source_task_id"] == task_id
    finally:
        app.dependency_overrides.clear()


def test_settings_disable_tool_enforcement():
    settings_store = SettingsStore(storage_path=None)
    registry = ToolRegistry(settings=Settings(), settings_store=settings_store)

    app.dependency_overrides[get_settings_store] = lambda: settings_store
    app.dependency_overrides[get_tool_registry] = lambda: registry

    try:
        client = TestClient(app)
        current = client.get("/api/settings").json()
        current["disabled_tools"] = {"web_search": True}
        updated = client.put("/api/settings", json=current)
        assert updated.status_code == 200
        assert updated.json()["disabled_tools"]["web_search"] is True

        tools = client.get("/api/tools").json()
        web_search = next(t for t in tools if t["name"] == "web_search")
        assert web_search["enabled"] is False

        try:
            registry.execute("web_search", {"query": "test"})
            assert False, "Expected disabled tool to raise ToolExecutionError"
        except ToolExecutionError as exc:
            assert "disabled" in str(exc).lower()
    finally:
        app.dependency_overrides.clear()
