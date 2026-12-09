"""Thread-safe persistent store for tasks, logs, and execution analytics."""

import json
import os
import threading
from pathlib import Path
from typing import Dict, List, Optional

from agent.schemas import LogEntry, TaskRecord, TaskStatus, utc_now_iso
from security import redact_secrets


class TaskStore:
    """Stores TaskRecord objects with optional JSON file persistence."""

    def __init__(self, storage_path: Optional[Path] = None):
        self._lock = threading.RLock()
        self._tasks: Dict[str, TaskRecord] = {}
        self._storage_path = storage_path
        if self._storage_path is not None:
            self._load()

    def _load(self) -> None:
        if not self._storage_path or not self._storage_path.exists():
            return
        try:
            raw = json.loads(self._storage_path.read_text(encoding="utf-8"))
            for item in raw:
                record = TaskRecord.model_validate(item)
                self._tasks[record.id] = record
        except Exception:
            # Do not crash startup if an incomplete file is present
            pass

    def _save(self) -> None:
        if not self._storage_path:
            return
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = [task.model_dump(mode="json") for task in self._tasks.values()]
        tmp_path = self._storage_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp_path, self._storage_path)

    def create(self, task: TaskRecord) -> TaskRecord:
        with self._lock:
            self._tasks[task.id] = task
            self._save()
            return task.model_copy(deep=True)

    def get(self, task_id: str) -> Optional[TaskRecord]:
        with self._lock:
            task = self._tasks.get(task_id)
            return task.model_copy(deep=True) if task else None

    def update(self, task: TaskRecord) -> TaskRecord:
        with self._lock:
            task.updated_at = utc_now_iso()
            self._tasks[task.id] = task
            self._save()
            return task.model_copy(deep=True)

    def append_log(self, task_id: str, stage: str, message: str, level: str = "info") -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            task.logs.append(LogEntry(stage=stage, level=level, message=redact_secrets(message)))
            task.updated_at = utc_now_iso()
            self._save()

    def list_tasks(
        self,
        status: Optional[TaskStatus] = None,
        search: Optional[str] = None,
    ) -> List[TaskRecord]:
        with self._lock:
            items = list(self._tasks.values())
            if status is not None:
                items = [t for t in items if t.status == status]
            if search:
                needle = search.lower().strip()
                items = [
                    t
                    for t in items
                    if needle in t.objective.lower()
                    or (t.plan and needle in t.plan.intent.lower())
                ]
            items.sort(key=lambda t: t.created_at, reverse=True)
            return [t.model_copy(deep=True) for t in items]

    def get_analytics(self) -> Dict:
        with self._lock:
            tasks = list(self._tasks.values())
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
