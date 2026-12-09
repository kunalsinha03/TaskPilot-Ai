"""Persistent AI memory store for task context, user preferences, and execution summaries."""

import json
import os
import threading
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field, field_validator

from agent.schemas import utc_now_iso
from config import Settings


class MemoryCategory(str, Enum):
    PREFERENCE = "preference"
    TASK_CONTEXT = "task_context"
    EXECUTION_SUMMARY = "execution_summary"
    FACT = "fact"


class MemoryRecord(BaseModel):
    id: str = Field(default_factory=lambda: f"mem-{uuid4().hex[:10]}")
    title: str = Field(..., min_length=2, max_length=200)
    content: str = Field(..., min_length=2, max_length=4000)
    category: MemoryCategory = MemoryCategory.TASK_CONTEXT
    tags: List[str] = Field(default_factory=list)
    source_task_id: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)


class CreateMemoryRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    content: str = Field(..., min_length=2, max_length=4000)
    category: MemoryCategory = MemoryCategory.PREFERENCE
    tags: List[str] = Field(default_factory=list)

    @field_validator("title", "content")
    @classmethod
    def validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Field must contain at least 2 non-whitespace characters.")
        return cleaned


class MemoryStore:
    """Thread-safe memory repository with local JSON persistence and optional Supabase sync."""

    def __init__(
        self,
        storage_path: Optional[Path] = None,
        settings: Optional[Settings] = None,
    ):
        self._lock = threading.RLock()
        self._memories: Dict[str, MemoryRecord] = {}
        self._storage_path = storage_path
        self._settings = settings
        if self._storage_path is not None:
            self._load()

    def _load(self) -> None:
        if not self._storage_path or not self._storage_path.exists():
            return
        try:
            raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
            for item in raw:
                record = MemoryRecord.model_validate(item)
                self._memories[record.id] = record
        except Exception:
            pass

    def _save(self) -> None:
        if not self._storage_path:
            return
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [m.model_dump(mode="json") for m in self._memories.values()]
        tmp_path = self._storage_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp_path, self._storage_path)

    def _sync_supabase_insert(self, record: MemoryRecord) -> None:
        if not self._settings:
            return
        url = self._settings.supabase_url.strip().rstrip("/")
        key = (self._settings.supabase_service_role_key or self._settings.supabase_anon_key).strip()
        if not url or not key:
            return
        try:
            with httpx.Client(timeout=5.0) as client:
                client.post(
                    f"{url}/rest/v1/memories",
                    headers={
                        "apikey": key,
                        "Authorization": f"Bearer {key}",
                        "Content-Type": "application/json",
                        "Prefer": "return=minimal",
                    },
                    json=record.model_dump(mode="json"),
                )
        except Exception:
            # Local persistence remains authoritative if remote sync fails
            pass

    def create(self, record: MemoryRecord) -> MemoryRecord:
        with self._lock:
            self._memories[record.id] = record
            self._save()
            self._sync_supabase_insert(record)
            return record.model_copy(deep=True)

    def delete(self, memory_id: str) -> bool:
        with self._lock:
            if memory_id not in self._memories:
                return False
            del self._memories[memory_id]
            self._save()
            return True

    def list_memories(
        self,
        category: Optional[MemoryCategory] = None,
        search: Optional[str] = None,
    ) -> List[MemoryRecord]:
        with self._lock:
            items = list(self._memories.values())
            if category is not None:
                items = [m for m in items if m.category == category]
            if search:
                needle = search.lower().strip()
                items = [
                    m
                    for m in items
                    if needle in m.title.lower()
                    or needle in m.content.lower()
                    or any(needle in t.lower() for t in m.tags)
                ]
            items.sort(key=lambda m: m.created_at, reverse=True)
            return [m.model_copy(deep=True) for m in items]

    def search_relevant(self, objective: str, limit: int = 5) -> List[MemoryRecord]:
        """Retrieve relevant saved preferences and prior context using keyword overlap."""
        with self._lock:
            tokens = {
                tok.strip(".,!?;:\"'()[]{}").lower()
                for tok in objective.split()
                if len(tok.strip(".,!?;:\"'()[]{}")) > 2
            }
            scored = []
            for mem in self._memories.values():
                haystack = f"{mem.title} {mem.content} {' '.join(mem.tags)}".lower()
                score = sum(1 for tok in tokens if tok in haystack)
                if mem.category == MemoryCategory.PREFERENCE:
                    score += 1
                if score > 0:
                    scored.append((score, mem.created_at, mem))

            scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
            return [item[2].model_copy(deep=True) for item in scored[:limit]]
