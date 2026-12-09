"""Sandboxed workspace file operations, Python execution, SQLite DB, and read-only Git tools."""

import ast
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

from config import ROOT_DIR, Settings
from tools.registry import ToolExecutionError

FORBIDDEN_IMPORTS = {
    "os",
    "subprocess",
    "shutil",
    "socket",
    "ctypes",
    "importlib",
    "http",
    "urllib",
    "requests",
    "httpx",
    "pathlib",
    "multiprocessing",
}
FORBIDDEN_CALLS = {
    "eval",
    "exec",
    "compile",
    "__import__",
    "system",
    "popen",
    "globals",
    "locals",
    "vars",
    "breakpoint",
}


def get_workspace_root() -> Path:
    if os.environ.get("VERCEL"):
        root = Path("/tmp/taskpilot_workspace")
    else:
        root = Path(ROOT_DIR) / "workspace"
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def _resolve_workspace_path(rel_path: str) -> Path:
    root = get_workspace_root()
    cleaned = (rel_path or "").strip().lstrip("/\\")
    if not cleaned:
        raise ToolExecutionError("Missing 'path' inside project workspace.", retryable=False)
    target = (root / cleaned).resolve()
    if not target.is_relative_to(root):
        raise ToolExecutionError(
            "Security block: path traversal outside workspace is forbidden.",
            retryable=False,
        )
    return target


def execute_workspace_file(tool_input: Dict[str, Any], _settings: Settings) -> Dict[str, Any]:
    """Read, write, list, or delete files strictly within the project workspace."""
    action = str(tool_input.get("action") or "list").strip().lower()
    root = get_workspace_root()

    if action == "list":
        files = [
            str(p.relative_to(root)).replace("\\", "/")
            for p in root.rglob("*")
            if p.is_file()
        ]
        return {"action": "list", "workspace": str(root), "files": sorted(files)}

    rel_path = str(tool_input.get("path") or "")
    target = _resolve_workspace_path(rel_path)

    if action == "write":
        content = str(tool_input.get("content") or "")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return {
            "action": "write",
            "path": str(target.relative_to(root)).replace("\\", "/"),
            "bytes": len(content.encode("utf-8")),
        }

    if action == "read":
        if not target.exists() or not target.is_file():
            raise ToolExecutionError(f"File '{rel_path}' not found in workspace.", retryable=False)
        return {
            "action": "read",
            "path": str(target.relative_to(root)).replace("\\", "/"),
            "content": target.read_text(encoding="utf-8")[:10000],
        }

    if action == "delete":
        if not target.exists() or not target.is_file():
            raise ToolExecutionError(f"File '{rel_path}' not found in workspace.", retryable=False)
        target.unlink()
        return {"action": "delete", "path": rel_path, "deleted": True}

    raise ToolExecutionError(f"Unsupported workspace_file action '{action}'.", retryable=False)


def validate_python_ast(source: str) -> None:
    """Reject dangerous imports and dynamic execution calls before running Python code."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ToolExecutionError(f"Python syntax error: {exc}", retryable=False) from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top_mod = alias.name.split(".")[0]
                if top_mod in FORBIDDEN_IMPORTS:
                    raise ToolExecutionError(
                        f"Blocked disallowed import '{alias.name}' in sandboxed Python.",
                        retryable=False,
                    )
        elif isinstance(node, ast.ImportFrom):
            top_mod = (node.module or "").split(".")[0]
            if top_mod in FORBIDDEN_IMPORTS:
                raise ToolExecutionError(
                    f"Blocked disallowed import '{node.module}' in sandboxed Python.",
                    retryable=False,
                )
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in FORBIDDEN_CALLS:
                raise ToolExecutionError(
                    f"Blocked disallowed call '{node.func.id}()' in sandboxed Python.",
                    retryable=False,
                )


def execute_python_sandbox(tool_input: Dict[str, Any], _settings: Settings) -> Dict[str, Any]:
    """Execute a workspace Python file or inline snippet in a restricted subprocess."""
    root = get_workspace_root()
    rel_path = str(tool_input.get("path") or "").strip()
    inline_code = str(tool_input.get("code") or "").strip()

    if rel_path:
        target = _resolve_workspace_path(rel_path)
        if not target.exists() or target.suffix != ".py":
            raise ToolExecutionError(
                "python_exec requires an existing .py file inside workspace.",
                retryable=False,
            )
        source = target.read_text(encoding="utf-8")
        validate_python_ast(source)
        cmd = [sys.executable, str(target)]
    elif inline_code:
        validate_python_ast(inline_code)
        cmd = [sys.executable, "-c", inline_code]
    else:
        raise ToolExecutionError("Provide 'path' or 'code' for python_exec.", retryable=False)

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ToolExecutionError("Python execution timed out after 10s.", retryable=False) from exc

    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout[:5000],
        "stderr": proc.stderr[:3000],
        "passed": proc.returncode == 0,
    }


def _get_sqlite_path() -> Path:
    if os.environ.get("VERCEL"):
        db_dir = Path("/tmp/taskpilot_data")
    else:
        db_dir = Path(ROOT_DIR) / "backend" / "data"
    db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir / "taskpilot_local.db"


def execute_local_db(tool_input: Dict[str, Any], _settings: Settings) -> Dict[str, Any]:
    """Perform parameterized CRUD operations against the local SQLite database."""
    action = str(tool_input.get("action") or "list").strip().lower()
    db_path = _get_sqlite_path()

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workspace_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        if action == "insert":
            key = str(tool_input.get("key") or "").strip()
            value = str(tool_input.get("value") or "").strip()
            if not key or not value:
                raise ToolExecutionError("local_db 'insert' requires 'key' and 'value'.", retryable=False)
            cur = conn.execute(
                "INSERT INTO workspace_records (key, value) VALUES (?, ?)",
                (key, value),
            )
            conn.commit()
            return {"action": "insert", "id": cur.lastrowid, "key": key}

        if action == "search":
            query = f"%{str(tool_input.get('query') or '').strip()}%"
            rows = conn.execute(
                "SELECT id, key, value, created_at FROM workspace_records WHERE key LIKE ? OR value LIKE ? ORDER BY id DESC LIMIT 20",
                (query, query),
            ).fetchall()
            return {"action": "search", "records": [dict(r) for r in rows]}

        if action == "list":
            rows = conn.execute(
                "SELECT id, key, value, created_at FROM workspace_records ORDER BY id DESC LIMIT 20"
            ).fetchall()
            return {"action": "list", "records": [dict(r) for r in rows]}

    raise ToolExecutionError(f"Unsupported local_db action '{action}'.", retryable=False)


def execute_git_ops(tool_input: Dict[str, Any], _settings: Settings) -> Dict[str, Any]:
    """Run safe, read-only Git repository inspection commands."""
    action = str(tool_input.get("action") or "status").strip().lower()
    allowed_cmds: Dict[str, List[str]] = {
        "status": ["git", "status", "--short"],
        "branch": ["git", "branch", "--show-current"],
        "log": ["git", "log", "--oneline", "-n", "5"],
        "diff_stat": ["git", "diff", "--stat"],
    }
    cmd = allowed_cmds.get(action)
    if not cmd:
        raise ToolExecutionError(
            f"Unsupported git_ops action '{action}'. Allowed: {', '.join(allowed_cmds)}.",
            retryable=False,
        )

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT_DIR),
            capture_output=True,
            text=True,
            timeout=5,
            shell=False,
        )
    except Exception as exc:
        raise ToolExecutionError(f"Git inspection failed: {exc}", retryable=False) from exc

    if proc.returncode != 0:
        raise ToolExecutionError(proc.stderr.strip() or "Git command failed.", retryable=False)

    return {"action": action, "output": proc.stdout.strip()}


def probe_workspace_file() -> Dict[str, Any]:
    root = get_workspace_root()
    return {"workspace": str(root), "writable": os.access(root, os.W_OK)}


def probe_python_sandbox() -> Dict[str, Any]:
    res = execute_python_sandbox({"code": "print(2 + 2)"}, Settings())
    return {"passed": res["passed"], "stdout": res["stdout"].strip()}


def probe_local_db() -> Dict[str, Any]:
    res = execute_local_db({"action": "list"}, Settings())
    return {"db_path": str(_get_sqlite_path()), "record_count": len(res["records"])}


def probe_git_ops() -> Dict[str, Any]:
    res = execute_git_ops({"action": "branch"}, Settings())
    return {"branch": res["output"] or "detached"}
