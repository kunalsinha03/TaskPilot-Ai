"""SQLite-backed thread-safe persistent store for tasks, logs, and execution analytics."""

import json
import logging
import sqlite3
import threading
from pathlib import Path
from typing import Dict, List, Optional

from agent.schemas import LogEntry, TaskRecord, TaskStatus, utc_now_iso
from security import redact_secrets

logger = logging.getLogger("taskpilot.task_store")


class TaskStore:
    """Stores TaskRecord objects in SQLite (with optional :memory: mode for unit tests)."""

    def __init__(self, storage_path: Optional[Path] = None):
        self._lock = threading.RLock()
        self._storage_path = storage_path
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
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    objective TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks (created_at DESC)"
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks (status)"
            )
            self._conn.commit()

    def _migrate_legacy_json(self) -> None:
        if not self._storage_path or not self._storage_path.exists():
            return
        try:
            count = self._conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            if count > 0:
                return
            raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
            for item in raw:
                record = TaskRecord.model_validate(item)
                self._upsert(record)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            logger.warning("Legacy tasks.json migration skipped: %s", exc)

    def _upsert(self, task: TaskRecord) -> None:
        self._conn.execute(
            """
            INSERT INTO tasks (id, objective, status, created_at, updated_at, payload_json)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                objective = excluded.objective,
                status = excluded.status,
                updated_at = excluded.updated_at,
                payload_json = excluded.payload_json
            """,
            (
                task.id,
                task.objective,
                task.status.value,
                task.created_at,
                task.updated_at,
                task.model_dump_json(),
            ),
        )
        self._conn.commit()

    def create(self, task: TaskRecord) -> TaskRecord:
        with self._lock:
            self._upsert(task)
            return task.model_copy(deep=True)

    def get(self, task_id: str) -> Optional[TaskRecord]:
        with self._lock:
            row = self._conn.execute(
                "SELECT payload_json FROM tasks WHERE id = ?",
                (task_id,),
            ).fetchone()
            if not row:
                return None
            return TaskRecord.model_validate_json(row["payload_json"])

    def find_active_duplicate(self, objective: str) -> Optional[TaskRecord]:
        """Return an active task with the exact same normalized objective, if one exists."""
        needle = objective.strip().lower()
        active_statuses = {
            TaskStatus.PENDING.value,
            TaskStatus.PLANNING.value,
            TaskStatus.EXECUTING.value,
            TaskStatus.VERIFYING.value,
            TaskStatus.AWAITING_APPROVAL.value,
            TaskStatus.AWAITING_CLARIFICATION.value,
        }
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM tasks WHERE status IN (?, ?, ?, ?, ?, ?) ORDER BY created_at DESC",
                tuple(active_statuses),
            ).fetchall()
            for row in rows:
                record = TaskRecord.model_validate_json(row["payload_json"])
                if record.objective.strip().lower() == needle:
                    return record
            return None

    def update(self, task: TaskRecord) -> TaskRecord:
        with self._lock:
            task.updated_at = utc_now_iso()
            self._upsert(task)
            return task.model_copy(deep=True)

    def append_log(self, task_id: str, stage: str, message: str, level: str = "info") -> None:
        with self._lock:
            task = self.get(task_id)
            if not task:
                return
            task.logs.append(LogEntry(stage=stage, level=level, message=redact_secrets(message)))
            task.updated_at = utc_now_iso()
            self._upsert(task)

    def list_tasks(
        self,
        status: Optional[TaskStatus] = None,
        search: Optional[str] = None,
    ) -> List[TaskRecord]:
        with self._lock:
            if status is not None:
                rows = self._conn.execute(
                    "SELECT payload_json FROM tasks WHERE status = ? ORDER BY created_at DESC",
                    (status.value,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT payload_json FROM tasks ORDER BY created_at DESC"
                ).fetchall()

            items = [TaskRecord.model_validate_json(r["payload_json"]) for r in rows]
            if search:
                needle = search.lower().strip()
                items = [
                    t
                    for t in items
                    if needle in t.objective.lower()
                    or (t.plan and needle in t.plan.intent.lower())
                ]
            return items

    def get_analytics(self) -> Dict:
        with self._lock:
            tasks = self.list_tasks()
            total = len(tasks)
            completed = sum(1 for t in tasks if t.status == TaskStatus.COMPLETED)
            failed = sum(1 for t in tasks if t.status == TaskStatus.FAILED)
            cancelled = sum(1 for t in tasks if t.status == TaskStatus.CANCELLED)
            active = sum(
                1
                for t in tasks
                if t.status
                in {
                    TaskStatus.PENDING,
                    TaskStatus.PLANNING,
                    TaskStatus.AWAITING_CLARIFICATION,
                    TaskStatus.AWAITING_APPROVAL,
                    TaskStatus.EXECUTING,
                    TaskStatus.VERIFYING,
                }
            )
            finished = completed + failed
            success_rate = round((completed / finished) * 100, 1) if finished > 0 else None
            failure_rate = round((failed / finished) * 100, 1) if finished > 0 else None

            durations = [t.duration_ms for t in tasks if t.duration_ms is not None]
            avg_duration_ms = round(sum(durations) / len(durations)) if durations else None

            tool_counts: Dict[str, int] = {}
            daily_trends: Dict[str, Dict[str, int]] = {}
            for task in tasks:
                day_key = task.created_at[:10]
                if day_key not in daily_trends:
                    daily_trends[day_key] = {"total": 0, "completed": 0, "failed": 0}
                daily_trends[day_key]["total"] += 1
                if task.status == TaskStatus.COMPLETED:
                    daily_trends[day_key]["completed"] += 1
                elif task.status == TaskStatus.FAILED:
                    daily_trends[day_key]["failed"] += 1

                if task.plan:
                    for step in task.plan.steps:
                        if step.attempts > 0 or step.status == "completed":
                            tool_counts[step.tool_name] = tool_counts.get(step.tool_name, 0) + 1

            return {
                "total_tasks": total,
                "completed_tasks": completed,
                "active_tasks": active,
                "failed_tasks": failed,
                "cancelled_tasks": cancelled,
                "success_rate": success_rate,
                "failure_rate": failure_rate,
                "avg_duration_ms": avg_duration_ms,
                "tool_usage": [
                    {"tool": k, "count": v}
                    for k, v in sorted(tool_counts.items(), key=lambda x: x[1], reverse=True)
                ],
                "activity_trends": [
                    {"date": k, **v}
                    for k, v in sorted(daily_trends.items())
                ],
            }
