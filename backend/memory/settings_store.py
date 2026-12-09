"""Workspace governance, model defaults, and tool permission settings store."""

import json
import logging
import os
import threading
from pathlib import Path
from typing import Dict, Literal, Optional

from pydantic import BaseModel, Field

logger = logging.getLogger("taskpilot.settings_store")


class AgentSettingsModel(BaseModel):
    ai_provider: Literal["auto", "gemini", "ollama"] = "auto"
    ollama_model: str = Field(default="qwen3:4b", min_length=1, max_length=100)
    gemini_model: str = Field(default="gemini-3.5-flash-lite", min_length=1, max_length=100)
    temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    max_retries: int = Field(default=2, ge=0, le=5)
    require_approval_for_external_writes: bool = True
    notify_on_completion: bool = True
    notify_on_approval_needed: bool = True
    operator_name: str = Field(default="Operator", min_length=1, max_length=100)
    workspace_label: str = Field(default="TaskPilot Primary", min_length=1, max_length=100)
    disabled_tools: Dict[str, bool] = Field(default_factory=dict)
    approval_overrides: Dict[str, bool] = Field(default_factory=dict)


class SettingsStore:
    """Thread-safe store for runtime agent governance and model preferences."""

    def __init__(
        self,
        storage_path: Optional[Path] = None,
        default_model: str = "gemini-3.5-flash-lite",
    ):
        self._lock = threading.RLock()
        self._storage_path = storage_path
        self._settings = AgentSettingsModel(gemini_model=default_model)
        if self._storage_path is not None:
            self._load()

    def _load(self) -> None:
        if not self._storage_path or not self._storage_path.exists():
            return
        try:
            raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
            self._settings = AgentSettingsModel.model_validate(raw)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.warning("Could not load settings file, using defaults: %s", exc)

    def _save(self) -> None:
        if not self._storage_path:
            return
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._storage_path.with_suffix(".tmp")
        tmp_path.write_text(
            self._settings.model_dump_json(indent=2),
            encoding="utf-8",
        )
        os.replace(tmp_path, self._storage_path)

    def get(self) -> AgentSettingsModel:
        with self._lock:
            return self._settings.model_copy(deep=True)

    def update(self, new_settings: AgentSettingsModel) -> AgentSettingsModel:
        with self._lock:
            self._settings = new_settings.model_copy(deep=True)
            self._save()
            return self._settings.model_copy(deep=True)

    def is_tool_enabled(self, tool_name: str) -> bool:
        with self._lock:
            return not bool(self._settings.disabled_tools.get(tool_name, False))

    def requires_approval(self, tool_name: str, default_requires: bool) -> bool:
        with self._lock:
            if tool_name in self._settings.approval_overrides:
                return bool(self._settings.approval_overrides[tool_name])
            if not self._settings.require_approval_for_external_writes:
                return False
            return default_requires
