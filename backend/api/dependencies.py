"""Shared runtime service instances for FastAPI routes."""

from functools import lru_cache
from pathlib import Path

from agent.graph import AutonomousAgentRunner
from agent.planner import GeminiPlanner
from config import ROOT_DIR, get_settings
from memory.memory_store import MemoryStore
from memory.oauth_store import OAuthTokenStore
from memory.settings_store import SettingsStore
from memory.store import TaskStore
from tools.registry import ToolRegistry


@lru_cache
def get_task_store() -> TaskStore:
    data_path = Path(ROOT_DIR) / "backend" / "data" / "tasks.json"
    return TaskStore(storage_path=data_path)


@lru_cache
def get_memory_store() -> MemoryStore:
    data_path = Path(ROOT_DIR) / "backend" / "data" / "memories.json"
    return MemoryStore(storage_path=data_path, settings=get_settings())


@lru_cache
def get_settings_store() -> SettingsStore:
    settings = get_settings()
    data_path = Path(ROOT_DIR) / "backend" / "data" / "settings.json"
    return SettingsStore(storage_path=data_path, default_model=settings.gemini_model)


@lru_cache
def get_oauth_store() -> OAuthTokenStore:
    data_path = Path(ROOT_DIR) / "backend" / "data" / "oauth_tokens.json"
    return OAuthTokenStore(storage_path=data_path)


@lru_cache
def get_tool_registry() -> ToolRegistry:
    return ToolRegistry(
        settings=get_settings(),
        settings_store=get_settings_store(),
        oauth_store=get_oauth_store(),
    )


@lru_cache
def get_planner() -> GeminiPlanner:
    return GeminiPlanner(settings=get_settings())


@lru_cache
def get_agent_runner() -> AutonomousAgentRunner:
    return AutonomousAgentRunner(
        store=get_task_store(),
        registry=get_tool_registry(),
        planner=get_planner(),
        memory_store=get_memory_store(),
        settings_store=get_settings_store(),
    )
