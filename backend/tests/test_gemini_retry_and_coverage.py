"""Tests for shared Gemini retry/fallback client and OAuthTokenStore security."""

from types import SimpleNamespace

import pytest

from agent.gemini_client import (
    GeminiCallError,
    build_candidate_models,
    generate_with_gemini_retry,
)
from memory.oauth_store import OAuthTokenStore


def test_build_candidate_models_preserves_order_and_uniqueness():
    models = build_candidate_models("gemini-3.5-flash")
    assert models[0] == "gemini-3.5-flash"
    assert len(models) == len(set(models))
    assert "gemini-3.5-flash-lite" in models


def test_gemini_client_recovers_from_503_and_404(monkeypatch):
    calls = []

    class FakeModels:
        def generate_content(self, model, contents, config):
            calls.append(model)
            if model == "gemini-3.5-flash-lite":
                raise RuntimeError("503 UNAVAILABLE")
            if model == "gemini-3.5-flash":
                raise RuntimeError("404 NOT_FOUND")
            return SimpleNamespace(text="OK_FROM_FALLBACK")

    class FakeClient:
        def __init__(self, api_key):
            self.models = FakeModels()

    import google.genai as genai_mod

    monkeypatch.setattr(genai_mod, "Client", FakeClient)
    monkeypatch.setattr("agent.gemini_client.time.sleep", lambda _s: None)

    used_model, text = generate_with_gemini_retry(
        api_key="test-key",
        primary_model="gemini-3.5-flash-lite",
        prompt="ping",
    )
    assert used_model == "gemini-2.5-flash"
    assert text == "OK_FROM_FALLBACK"
    assert calls.count("gemini-3.5-flash-lite") == 2
    assert calls.count("gemini-3.5-flash") == 1


def test_gemini_client_raises_on_non_transient_error(monkeypatch):
    class FakeModels:
        def generate_content(self, model, contents, config):
            raise ValueError("Invalid API key")

    class FakeClient:
        def __init__(self, api_key):
            self.models = FakeModels()

    import google.genai as genai_mod

    monkeypatch.setattr(genai_mod, "Client", FakeClient)
    with pytest.raises(GeminiCallError, match="Invalid API key"):
        generate_with_gemini_retry(
            api_key="bad-key",
            primary_model="gemini-3.5-flash-lite",
            prompt="ping",
        )


def test_oauth_store_single_use_state_and_token_persistence(tmp_path):
    token_path = tmp_path / "oauth_tokens.json"
    store = OAuthTokenStore(storage_path=token_path)

    store.create_state("csrf-abc")
    assert store.consume_state("csrf-abc") is True
    assert store.consume_state("csrf-abc") is False

    store.save_google_tokens({"access_token": "tok-1", "refresh_token": "ref-1"})
    reloaded = OAuthTokenStore(storage_path=token_path)
    assert reloaded.get_google_access_token() == "tok-1"
    assert reloaded.get_google_refresh_token() == "ref-1"
