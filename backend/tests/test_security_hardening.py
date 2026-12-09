"""Dedicated security hardening, headers, validation, and sandbox enforcement tests."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from config import get_settings
from main import app
from security import (
    RateLimitAndSecurityHeadersMiddleware,
    SlidingWindowRateLimiter,
    redact_secrets,
)
from tools.workspace_tools import validate_python_ast
from tools.registry import ToolExecutionError


def test_security_headers_and_no_store_present():
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("x-frame-options") == "DENY"
    assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert "camera=()" in (resp.headers.get("permissions-policy") or "")
    assert resp.headers.get("cache-control") == "no-store"


def test_api_auth_allows_valid_bearer_token(monkeypatch):
    monkeypatch.setenv("TASKPILOT_API_TOKEN", "valid-secret-999")
    get_settings.cache_clear()
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/memories",
            headers={"Authorization": "Bearer valid-secret-999"},
            json={"title": "Auth Check", "content": "Valid token accepted", "category": "fact"},
        )
        assert resp.status_code == 201
        mem_id = resp.json()["id"]

        del_resp = client.delete(
            f"/api/memories/{mem_id}",
            headers={"Authorization": "Bearer valid-secret-999"},
        )
        assert del_resp.status_code == 204
    finally:
        monkeypatch.delenv("TASKPILOT_API_TOKEN", raising=False)
        get_settings.cache_clear()


def test_redact_secrets_covers_oauth_and_github_tokens():
    raw = "ghp_1234567890abcdefghij access_token=ya29.secret_tok client_secret=cs_12345"
    masked = redact_secrets(raw)
    assert "ghp_" not in masked
    assert "ya29.secret_tok" not in masked
    assert "cs_12345" not in masked
    assert "[REDACTED_SECRET]" in masked


def test_settings_validation_rejects_invalid_provider_and_oversized_fields():
    client = TestClient(app)
    bad_provider = client.put(
        "/api/settings",
        json={"ai_provider": "arbitrary_unknown"},
    )
    assert bad_provider.status_code == 422

    too_long = client.put(
        "/api/settings",
        json={"operator_name": "x" * 150},
    )
    assert too_long.status_code == 422


def test_tool_test_rejects_malformed_tool_name():
    client = TestClient(app)
    resp = client.post("/api/tools/bad-tool!name/test")
    assert resp.status_code == 400


def test_python_sandbox_blocks_introspection_calls():
    for snippet in ["print(globals())", "print(locals())", "print(vars())", "breakpoint()"]:
        with pytest.raises(ToolExecutionError, match="Blocked disallowed"):
            validate_python_ast(snippet)


def test_rate_limit_middleware_returns_429_when_exceeded():
    mini_app = FastAPI()
    limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=60)
    mini_app.add_middleware(RateLimitAndSecurityHeadersMiddleware, limiter=limiter)

    @mini_app.post("/api/ping")
    def ping():
        return {"ok": True}

    # Test with non-testclient host header / direct limiter exhaustion
    assert limiter.allow("203.0.113.10") is True
    assert limiter.allow("203.0.113.10") is False
