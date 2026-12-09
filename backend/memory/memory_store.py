"""SQLite-backed AI memory store with relevance filtering and optional Supabase sync."""

import json
import logging
import sqlite3
import threading
from enum import Enum
from pathlib import Path
from typing import List, Optional
from uuid import uuid4

import httpx
from pydantic import BaseModel, Field, field_validator

from agent.schemas import utc_now_iso
from config import Settings

logger = logging.getLogger("taskpilot.memory_store")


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
    """Thread-safe SQLite memory repository with relevance thresholding."""

    def __init__(
        self,
        storage_path: Optional[Path] = None,
        settings: Optional[Settings] = None,
    ):
        self._lock = threading.RLock()
        self._storage_path = storage_path
        self._settings = settings
        if self._storage_path is not None:
            self._storage_path.parent.mkdir(parents=True, exist_ok=True)
            db_target = str(self._storage_path.with_suffix(".db"))
        else:
            db_target = ":memory:"

        self._conn = sqlite3.connect(db_target, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        self._migrate_legacy_json()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_category ON memories (category)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_memories_created ON memories (created_at DESC)"
            )
            self._conn.commit()

    def _migrate_legacy_json(self) -> None:
        if not self._storage_path or not self._storage_path.exists():
            return
        try:
            count = self._conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
            if count > 0:
                return
            raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
            for item in raw:
                record = MemoryRecord.model_validate(item)
                self._insert(record)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.warning("Legacy memories.json migration skipped: %s", exc)

    def _insert(self, record: MemoryRecord) -> None:
        self._conn.execute(
            """
            INSERT OR REPLACE INTO memories (id, category, created_at, payload_json)
            VALUES (?, ?, ?, ?)
            """,
            (
                record.id,
                record.category.value,
                record.created_at,
                record.model_dump_json(),
            ),
        )
        self._conn.commit()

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
        except httpx.HTTPError as exc:
            logger.warning("Supabase memory sync skipped: %s", exc)

    def create(self, record: MemoryRecord) -> MemoryRecord:
        with self._lock:
            self._insert(record)
            self._sync_supabase_insert(record)
            return record.model_copy(deep=True)

    def delete(self, memory_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def list_memories(
        self,
        category: Optional[MemoryCategory] = None,
        search: Optional[str] = None,
    ) -> List[MemoryRecord]:
        with self._lock:
            if category is not None:
                rows = self._conn.execute(
                    "SELECT payload_json FROM memories WHERE category = ? ORDER BY created_at DESC",
                    (category.value,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT payload_json FROM memories ORDER BY created_at DESC"
                ).fetchall()

            items = [MemoryRecord.model_validate_json(r["payload_json"]) for r in rows]
            if search:
                needle = search.lower().strip()
                items = [
                    m
                    for m in items
                    if needle in m.title.lower()
                    or needle in m.content.lower()
                    or any(needle in t.lower() for t in m.tags)
                ]
            return items

    def search_relevant(self, objective: str, limit: int = 5, min_overlap: int = 1) -> List[MemoryRecord]:
        """Retrieve relevant memories strictly requiring keyword/tag overlap (prevents irrelevant pollution)."""
        stop_words = {"the", "and", "for", "with", "this", "that", "from", "into", "about", "your"}
        tokens = {
            tok.strip(".,!?;:\"'()[]{}").lower()
            for tok in objective.split()
            if len(tok.strip(".,!?;:\"'()[]{}")) > 2
        } - stop_words

        if not tokens:
            return []

        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM memories ORDER BY created_at DESC"
            ).fetchall()

            scored = []
            for r in rows:
                mem = MemoryRecord.model_validate_json(r["payload_json"])
                haystack = f"{mem.title} {mem.content} {' '.join(mem.tags)}".lower()
                overlap = sum(1 for tok in tokens if tok in haystack)
                if overlap >= min_overlap:
                    rank = overlap + (0.5 if mem.category == MemoryCategory.PREFERENCE else 0.0)
                    scored.append((rank, mem.created_at, mem))

            scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
            return [item[2].model_copy(deep=True) for item in scored[:limit]]
