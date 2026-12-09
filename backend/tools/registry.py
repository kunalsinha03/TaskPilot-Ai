"""Controlled tool registry, permission gating, and live connectivity verification."""

import importlib.util
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

import httpx

from agent.schemas import ConnectionStatus, ToolDescriptor, ToolTestResult
from config import Settings, get_settings
from memory.oauth_store import OAuthTokenStore
from memory.settings_store import SettingsStore


class ToolExecutionError(Exception):
    """Raised when a tool cannot execute or fails validation."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class RegisteredTool:
    name: str
    display_name: str
    category: str
    description: str
    requires_approval: bool
    env_vars: List[str]
    has_credentials: Callable[[Settings], bool]
    handler: Callable[[Dict[str, Any], Settings], Any]
    probe: Optional[Callable[[Settings], Dict[str, Any]]] = None


GITHUB_REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def _execute_gemini_reasoning(
    tool_input: Dict[str, Any],
    settings: Settings,
    settings_store: Optional[SettingsStore] = None,
) -> Dict[str, Any]:
    """Use Google GenAI SDK to synthesize or reason over task data."""
    if not settings.gemini_api_key:
        raise ToolExecutionError(
            "GEMINI_API_KEY is not configured in environment variables.",
            retryable=False,
        )

    from google import genai
    from google.genai import types

    prompt = str(tool_input.get("prompt") or tool_input.get("query") or "").strip()
    if not prompt:
        raise ToolExecutionError("Missing 'prompt' for gemini_reasoning tool.", retryable=False)

    runtime_cfg = settings_store.get() if settings_store else None
    model_name = runtime_cfg.gemini_model if runtime_cfg else settings.gemini_model
    temperature = runtime_cfg.temperature if runtime_cfg else 0.2

    client = genai.Client(api_key=settings.gemini_api_key)
    candidates = [model_name] + [
        m for m in ("gemini-3.5-flash", "gemini-2.5-flash", "gemini-2.0-flash") if m != model_name
    ]
    last_exc: Optional[Exception] = None

    for candidate in candidates:
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=candidate,
                    contents=prompt,
                    config=types.GenerateContentConfig(temperature=temperature),
                )
                text = (response.text or "").strip()
                if text:
                    return {"model": candidate, "content": text}
            except Exception as exc:
                last_exc = exc
                msg = str(exc).upper()
                if "404" in msg or "NOT_FOUND" in msg:
                    break
                if any(k in msg for k in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED")):
                    if attempt == 0:
                        time.sleep(0.8)
                        continue
                    break
                raise ToolExecutionError(f"Gemini error ({candidate}): {exc}", retryable=False) from exc

    raise ToolExecutionError(
        f"Gemini temporarily unavailable across models: {last_exc}",
        retryable=True,
    )


def _probe_gemini(settings: Settings, settings_store: Optional[SettingsStore] = None) -> Dict[str, Any]:
    result = _execute_gemini_reasoning({"prompt": "Reply with OK."}, settings, settings_store)
    return {"model": result["model"], "reply": result["content"][:40]}


def _execute_github(tool_input: Dict[str, Any], settings: Settings) -> Dict[str, Any]:
    """Query GitHub REST API for repository metadata or issues."""
    repo = str(tool_input.get("repo") or "").strip()
    if repo.startswith("https://github.com/"):
        repo = repo[len("https://github.com/") :].strip("/")
    if not GITHUB_REPO_PATTERN.match(repo):
        raise ToolExecutionError(
            "GitHub tool requires 'repo' in valid 'owner/name' format.",
            retryable=False,
        )

    action = str(tool_input.get("action") or "repo_info").strip().lower()
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "TaskPilot-AI",
    }
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"

    try:
        with httpx.Client(timeout=15.0) as client:
            if action == "list_issues":
                resp = client.get(
                    f"https://api.github.com/repos/{repo}/issues",
                    headers=headers,
                    params={"state": "open", "per_page": 5},
                )
                resp.raise_for_status()
                issues = [
                    {"number": i.get("number"), "title": i.get("title"), "url": i.get("html_url")}
                    for i in resp.json()
                ]
                return {"repo": repo, "issues": issues}

            resp = client.get(f"https://api.github.com/repos/{repo}", headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except httpx.TimeoutException as exc:
        raise ToolExecutionError(f"GitHub request timed out: {exc}", retryable=True) from exc
    except httpx.HTTPStatusError as exc:
        retryable = exc.response.status_code >= 500
        raise ToolExecutionError(
            f"GitHub API returned HTTP {exc.response.status_code} for {repo}.",
            retryable=retryable,
        ) from exc
    except httpx.HTTPError as exc:
        raise ToolExecutionError(f"GitHub network error: {exc}", retryable=True) from exc

    return {
        "full_name": data.get("full_name"),
        "description": data.get("description"),
        "stars": data.get("stargazers_count"),
        "open_issues": data.get("open_issues_count"),
        "default_branch": data.get("default_branch"),
        "html_url": data.get("html_url"),
    }


def _probe_github(settings: Settings) -> Dict[str, Any]:
    if not settings.github_token:
        raise ToolExecutionError(
            "GITHUB_TOKEN is not configured in environment variables.",
            retryable=False,
        )
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "TaskPilot-AI",
        "Authorization": f"Bearer {settings.github_token}",
    }
    with httpx.Client(timeout=15.0) as client:
        resp = client.get("https://api.github.com/user", headers=headers)
        resp.raise_for_status()
        return {"login": resp.json().get("login")}


class ToolRegistry:
    """Central registry controlling tool discovery, live testing, and safe execution."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        settings_store: Optional[SettingsStore] = None,
        oauth_store: Optional[OAuthTokenStore] = None,
    ):
        self._settings = settings or get_settings()
        self._settings_store = settings_store
        self._oauth_store = oauth_store
        self._tools: Dict[str, RegisteredTool] = {}
        self._last_tests: Dict[str, ToolTestResult] = {}
        self._register_defaults()

    def _has_google_token(self, settings: Settings) -> bool:
        if settings.google_access_token.strip():
            return True
        if self._oauth_store and (
            self._oauth_store.get_google_access_token()
            or self._oauth_store.get_google_refresh_token()
        ):
            return True
        return False

    def _register_defaults(self) -> None:
        from tools.browser_tool import execute_browser_automation, test_playwright_connection
        from tools.google_workspace import (
            execute_gmail,
            execute_google_calendar,
            test_gmail_connection,
            test_google_calendar_connection,
        )
        from tools.search_tool import execute_ddgs_search, test_ddgs_connection
        from tools.workspace_tools import (
            execute_git_ops,
            execute_local_db,
            execute_python_sandbox,
            execute_workspace_file,
            probe_git_ops,
            probe_local_db,
            probe_python_sandbox,
            probe_workspace_file,
        )

        defaults = [
            RegisteredTool(
                name="gemini_reasoning",
                display_name="Google Gemini",
                category="Reasoning Engine",
                description="Structured synthesis, summarization, and multi-step reasoning via Gemini API.",
                requires_approval=False,
                env_vars=["GEMINI_API_KEY"],
                has_credentials=lambda s: bool(s.gemini_api_key.strip()),
                handler=lambda inp, s: _execute_gemini_reasoning(inp, s, self._settings_store),
                probe=lambda s: _probe_gemini(s, self._settings_store),
            ),
            RegisteredTool(
                name="web_search",
                display_name="DuckDuckGo Search (DDGS)",
                category="Information Retrieval",
                description="Live web search returning structured title, URL, and snippet results without an API key.",
                requires_approval=False,
                env_vars=[],
                has_credentials=lambda _s: importlib.util.find_spec("ddgs") is not None,
                handler=execute_ddgs_search,
                probe=test_ddgs_connection,
            ),
            RegisteredTool(
                name="browser_automation",
                display_name="Playwright Browser",
                category="Browser Automation",
                description="Controlled headless browser navigation and structured page extraction.",
                requires_approval=True,
                env_vars=[],
                has_credentials=lambda _s: importlib.util.find_spec("playwright") is not None,
                handler=execute_browser_automation,
                probe=lambda _s: test_playwright_connection(),
            ),
            RegisteredTool(
                name="gmail",
                display_name="Gmail",
                category="Communication",
                description="Read or send emails via Google OAuth with mandatory human approval before sending.",
                requires_approval=True,
                env_vars=["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"],
                has_credentials=self._has_google_token,
                handler=lambda inp, s: execute_gmail(inp, s, self._oauth_store),
                probe=lambda s: test_gmail_connection(s, self._oauth_store),
            ),
            RegisteredTool(
                name="google_calendar",
                display_name="Google Calendar",
                category="Scheduling",
                description="Inspect availability and create calendar events via Google OAuth with approval gating.",
                requires_approval=True,
                env_vars=["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"],
                has_credentials=self._has_google_token,
                handler=lambda inp, s: execute_google_calendar(inp, s, self._oauth_store),
                probe=lambda s: test_google_calendar_connection(s, self._oauth_store),
            ),
            RegisteredTool(
                name="github",
                display_name="GitHub",
                category="Code & Repositories",
                description="Inspect repositories, issues, and activity via GitHub REST API.",
                requires_approval=False,
                env_vars=["GITHUB_TOKEN"],
                has_credentials=lambda s: bool(s.github_token.strip()),
                handler=_execute_github,
                probe=_probe_github,
            ),
            RegisteredTool(
                name="workspace_file",
                display_name="Workspace Files",
                category="Workspace Storage",
                description="Read, write, list, or delete files strictly inside the sandboxed project workspace.",
                requires_approval=False,
                env_vars=[],
                has_credentials=lambda _s: True,
                handler=execute_workspace_file,
                probe=lambda _s: probe_workspace_file(),
            ),
            RegisteredTool(
                name="python_exec",
                display_name="Python Sandbox",
                category="Code Execution",
                description="Execute AST-validated Python scripts inside the isolated workspace with a 10s timeout.",
                requires_approval=False,
                env_vars=[],
                has_credentials=lambda _s: True,
                handler=execute_python_sandbox,
                probe=lambda _s: probe_python_sandbox(),
            ),
            RegisteredTool(
                name="local_db",
                display_name="Local SQLite DB",
                category="Database",
                description="Store and query structured workspace records in a parameterized SQLite database.",
                requires_approval=False,
                env_vars=[],
                has_credentials=lambda _s: True,
                handler=execute_local_db,
                probe=lambda _s: probe_local_db(),
            ),
            RegisteredTool(
                name="git_ops",
                display_name="Git Inspector",
                category="Version Control",
                description="Read-only Git repository inspection (status, branch, log, diff_stat).",
                requires_approval=False,
                env_vars=[],
                has_credentials=lambda _s: True,
                handler=execute_git_ops,
                probe=lambda _s: probe_git_ops(),
            ),
        ]
        for tool in defaults:
            self._tools[tool.name] = tool

    def _derive_status(self, tool: RegisteredTool) -> tuple[ConnectionStatus, bool, str, Optional[str]]:
        cached = self._last_tests.get(tool.name)
        if cached is not None:
            return cached.connection_status, cached.ok, cached.message, cached.checked_at

        if tool.name in {"workspace_file", "python_exec", "local_db", "git_ops"}:
            return (
                ConnectionStatus.PERMISSION_REQUIRED,
                False,
                "Local capability ready. Click Test Connection to verify.",
                None,
            )

        if tool.name == "web_search":
            if not tool.has_credentials(self._settings):
                return (
                    ConnectionStatus.CONNECTION_FAILED,
                    False,
                    "ddgs package is not installed in backend/.venv.",
                    None,
                )
            return (
                ConnectionStatus.PERMISSION_REQUIRED,
                False,
                "No API key required. Click Test Connection to verify live DDGS search.",
                None,
            )

        if tool.name == "browser_automation":
            if not tool.has_credentials(self._settings):
                return (
                    ConnectionStatus.CONNECTION_FAILED,
                    False,
                    "Playwright package is not installed in backend/.venv.",
                    None,
                )
            return (
                ConnectionStatus.PERMISSION_REQUIRED,
                False,
                "Click Test Connection to verify Chromium browser launch.",
                None,
            )

        if tool.name in {"gmail", "google_calendar"}:
            if self._has_google_token(self._settings):
                return (
                    ConnectionStatus.PERMISSION_REQUIRED,
                    False,
                    "Click Test Connection to verify live Google OAuth access.",
                    None,
                )
            if self._settings.google_client_id and self._settings.google_client_secret:
                return (
                    ConnectionStatus.PERMISSION_REQUIRED,
                    False,
                    "Google OAuth authorization required.",
                    None,
                )
            return (
                ConnectionStatus.MISSING_CREDENTIALS,
                False,
                f"Missing {', '.join(tool.env_vars)} in backend .env.",
                None,
            )

        if not tool.has_credentials(self._settings):
            return (
                ConnectionStatus.MISSING_CREDENTIALS,
                False,
                f"Missing {', '.join(tool.env_vars)} in backend .env.",
                None,
            )

        return (
            ConnectionStatus.PERMISSION_REQUIRED,
            False,
            "Credentials present. Click Test Connection to verify.",
            None,
        )

    def test_connection(self, name: str) -> ToolTestResult:
        """Run a real connectivity/capability probe for the requested tool."""
        tool = self._tools.get(name)
        if not tool:
            raise ToolExecutionError(f"Unknown tool '{name}'.", retryable=False)

        if tool.name in {"gmail", "google_calendar"} and not self._has_google_token(self._settings):
            if self._settings.google_client_id and self._settings.google_client_secret:
                result = ToolTestResult(
                    tool_name=name,
                    connection_status=ConnectionStatus.PERMISSION_REQUIRED,
                    ok=False,
                    message="Google OAuth consent is required before testing.",
                )
            else:
                result = ToolTestResult(
                    tool_name=name,
                    connection_status=ConnectionStatus.MISSING_CREDENTIALS,
                    ok=False,
                    message=f"Missing {', '.join(tool.env_vars)} in backend .env.",
                )
            self._last_tests[name] = result
            return result

        if tool.name not in {"browser_automation", "web_search", "workspace_file", "python_exec", "local_db", "git_ops"} and not tool.has_credentials(self._settings):
            result = ToolTestResult(
                tool_name=name,
                connection_status=ConnectionStatus.MISSING_CREDENTIALS,
                ok=False,
                message=f"Missing {', '.join(tool.env_vars)} in backend .env.",
            )
            self._last_tests[name] = result
            return result

        if not tool.probe:
            result = ToolTestResult(
                tool_name=name,
                connection_status=ConnectionStatus.CONNECTION_FAILED,
                ok=False,
                message="No live connectivity probe defined for this tool.",
            )
            self._last_tests[name] = result
            return result

        try:
            details = tool.probe(self._settings)
            result = ToolTestResult(
                tool_name=name,
                connection_status=ConnectionStatus.CONNECTED,
                ok=True,
                message="Live connection verified.",
                details=details,
            )
        except Exception as exc:
            result = ToolTestResult(
                tool_name=name,
                connection_status=ConnectionStatus.CONNECTION_FAILED,
                ok=False,
                message=str(exc),
            )

        self._last_tests[name] = result
        return result

    def list_descriptors(self) -> List[ToolDescriptor]:
        """Return public tool metadata with accurate readiness and policy status."""
        descriptors: List[ToolDescriptor] = []
        for t in self._tools.values():
            enabled = self._settings_store.is_tool_enabled(t.name) if self._settings_store else True
            requires_approval = (
                self._settings_store.requires_approval(t.name, t.requires_approval)
                if self._settings_store
                else t.requires_approval
            )
            conn_status, ok, status_msg, checked_at = self._derive_status(t)
            is_available = t.has_credentials(self._settings)
            descriptors.append(
                ToolDescriptor(
                    name=t.name,
                    display_name=t.display_name,
                    category=t.category,
                    description=t.description,
                    requires_approval=requires_approval,
                    enabled=enabled,
                    available=is_available,
                    configured=ok,
                    connection_status=conn_status,
                    status_message=status_msg,
                    last_checked_at=checked_at,
                    env_vars=t.env_vars,
                )
            )
        return descriptors

    def get(self, name: str) -> Optional[RegisteredTool]:
        return self._tools.get(name)

    def register_custom(self, tool: RegisteredTool) -> None:
        """Allow registering or overriding a tool handler (useful for extensions and tests)."""
        self._tools[tool.name] = tool

    def execute(self, name: str, tool_input: Dict[str, Any]) -> Any:
        """Validate tool existence, policy permissions, and run its handler safely."""
        tool = self._tools.get(name)
        if not tool:
            raise ToolExecutionError(f"Unknown or disallowed tool '{name}'.", retryable=False)
        if self._settings_store and not self._settings_store.is_tool_enabled(name):
            raise ToolExecutionError(
                f"Tool '{name}' is disabled by workspace permission settings.",
                retryable=False,
            )
        return tool.handler(tool_input, self._settings)
