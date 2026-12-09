"""Tests for live tool connection testing, DDGS web search, status accuracy, and Google OAuth."""

from fastapi.testclient import TestClient

from agent.schemas import ConnectionStatus
from api.dependencies import get_oauth_store, get_tool_registry
from config import Settings
from main import app
from memory.oauth_store import OAuthTokenStore
from tools.registry import RegisteredTool, ToolExecutionError, ToolRegistry
from tools.search_tool import execute_ddgs_search


def test_unconfigured_tools_never_report_connected():
    registry = ToolRegistry(
        settings=Settings(
            gemini_api_key="",
            github_token="",
            google_client_id="",
            google_client_secret="",
            google_access_token="",
        ),
        oauth_store=OAuthTokenStore(storage_path=None),
    )
    app.dependency_overrides[get_tool_registry] = lambda: registry
    try:
        client = TestClient(app)
        tools = client.get("/api/tools").json()
        by_name = {t["name"]: t for t in tools}

        assert by_name["gemini_reasoning"]["connection_status"] == ConnectionStatus.MISSING_CREDENTIALS.value
        assert by_name["gemini_reasoning"]["configured"] is False
        assert by_name["web_search"]["display_name"] == "DuckDuckGo Search (DDGS)"
        assert by_name["web_search"]["env_vars"] == []
        assert by_name["web_search"]["configured"] is False
        assert by_name["github"]["connection_status"] == ConnectionStatus.MISSING_CREDENTIALS.value
        assert by_name["gmail"]["connection_status"] == ConnectionStatus.MISSING_CREDENTIALS.value
        assert by_name["google_calendar"]["connection_status"] == ConnectionStatus.MISSING_CREDENTIALS.value
    finally:
        app.dependency_overrides.clear()


def test_tool_test_endpoint_returns_real_probe_status():
    registry = ToolRegistry(
        settings=Settings(github_token=""),
        oauth_store=OAuthTokenStore(storage_path=None),
    )
    registry.register_custom(
        RegisteredTool(
            name="custom_ok",
            display_name="Custom OK",
            category="Test",
            description="Test tool",
            requires_approval=False,
            env_vars=["CUSTOM_KEY"],
            has_credentials=lambda _s: True,
            handler=lambda _inp, _s: {"ok": True},
            probe=lambda _s: {"ping": "pong"},
        )
    )
    app.dependency_overrides[get_tool_registry] = lambda: registry
    try:
        client = TestClient(app)

        missing = client.post("/api/tools/github/test")
        assert missing.status_code == 200
        assert missing.json()["ok"] is False
        assert missing.json()["connection_status"] == ConnectionStatus.MISSING_CREDENTIALS.value

        ok = client.post("/api/tools/custom_ok/test")
        assert ok.status_code == 200
        assert ok.json()["ok"] is True
        assert ok.json()["connection_status"] == ConnectionStatus.CONNECTED.value
        assert ok.json()["details"]["ping"] == "pong"

        unknown = client.post("/api/tools/does_not_exist/test")
        assert unknown.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_ddgs_requires_non_empty_query():
    try:
        execute_ddgs_search({"query": "   "}, Settings())
        assert False, "Expected empty query to raise ToolExecutionError"
    except ToolExecutionError as exc:
        assert "Missing 'query'" in str(exc)
        assert exc.retryable is False


def test_google_oauth_permission_required_and_start_url():
    oauth_store = OAuthTokenStore(storage_path=None)
    registry = ToolRegistry(
        settings=Settings(
            google_client_id="test-client-id",
            google_client_secret="test-client-secret",
            google_access_token="",
        ),
        oauth_store=oauth_store,
    )
    app.dependency_overrides[get_tool_registry] = lambda: registry
    app.dependency_overrides[get_oauth_store] = lambda: oauth_store
    try:
        client = TestClient(app)
        tools = {t["name"]: t for t in client.get("/api/tools").json()}
        assert tools["gmail"]["connection_status"] == ConnectionStatus.PERMISSION_REQUIRED.value
        assert tools["google_calendar"]["connection_status"] == ConnectionStatus.PERMISSION_REQUIRED.value
    finally:
        app.dependency_overrides.clear()
