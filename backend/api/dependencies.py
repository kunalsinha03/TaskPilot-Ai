"""Shared runtime service instances for FastAPI routes."""

import os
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


def _data_dir() -> Path:
    if os.environ.get("VERCEL"):
        return Path("/tmp/taskpilot_data")
    return Path(ROOT_DIR) / "backend" / "data"


@lru_cache
def get_task_store() -> TaskStore:
    return TaskStore(storage_path=_data_dir() / "tasks.json")


@lru_cache
def get_memory_store() -> MemoryStore:
    return MemoryStore(storage_path=_data_dir() / "memories.json", settings=get_settings())


@lru_cache
def get_settings_store() -> SettingsStore:
    settings = get_settings()
    return SettingsStore(storage_path=_data_dir() / "settings.json", default_model=settings.gemini_model)


@lru_cache
def get_oauth_store() -> OAuthTokenStore:
    return OAuthTokenStore(storage_path=_data_dir() / "oauth_tokens.json")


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
