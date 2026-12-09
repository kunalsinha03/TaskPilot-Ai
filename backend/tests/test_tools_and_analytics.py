"""Tests for SSRF browser URL validation, Google Workspace adapters, and analytics trends."""

import pytest

from agent.schemas import TaskRecord, TaskStatus
from config import Settings
from memory.store import TaskStore
from tools.browser_tool import validate_public_url
from tools.google_workspace import execute_gmail, execute_google_calendar
from tools.registry import ToolExecutionError


def test_browser_blocks_localhost_and_private_ips():
    for bad_url in [
        "http://localhost:8000/api/health",
        "http://127.0.0.1:5173",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.1/admin",
        "file:///etc/passwd",
    ]:
        with pytest.raises(ToolExecutionError):
            validate_public_url(bad_url)


def test_google_tools_require_access_token():
    settings = Settings(google_access_token="")
    with pytest.raises(ToolExecutionError, match="GOOGLE_ACCESS_TOKEN"):
        execute_gmail({"action": "list"}, settings)
    with pytest.raises(ToolExecutionError, match="GOOGLE_ACCESS_TOKEN"):
        execute_google_calendar({"action": "list"}, settings)


def test_analytics_includes_activity_trends():
    store = TaskStore(storage_path=None)
    t1 = TaskRecord(objective="Run 1", status=TaskStatus.COMPLETED)
    t2 = TaskRecord(objective="Run 2", status=TaskStatus.FAILED)
    store.create(t1)
    store.create(t2)

    stats = store.get_analytics()
    assert stats["total_tasks"] == 2
    assert len(stats["activity_trends"]) == 1
    assert stats["activity_trends"][0]["total"] == 2
    assert stats["activity_trends"][0]["completed"] == 1
    assert stats["activity_trends"][0]["failed"] == 1
