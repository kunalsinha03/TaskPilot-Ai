"""Shared Google Gemini API client with transient 503/429 retry and model fallback."""

import time
from typing import Any, List, Optional, Tuple


FALLBACK_MODELS: Tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
)


class GeminiCallError(Exception):
    """Raised when Gemini API calls fail across all candidate models."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def build_candidate_models(primary_model: str) -> List[str]:
    """Return ordered list starting with primary_model followed by distinct fallbacks."""
    candidates = [primary_model]
    for model in FALLBACK_MODELS:
        if model not in candidates:
            candidates.append(model)
    return candidates


def generate_with_gemini_retry(
    api_key: str,
    primary_model: str,
    prompt: str,
    temperature: float = 0.2,
    response_schema: Any = None,
) -> Tuple[str, str]:
    """Invoke Gemini with automatic retry and fallback; returns (model_used, text)."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    candidates = build_candidate_models(primary_model)
    last_exc: Optional[Exception] = None

    config_kwargs = {"temperature": temperature}
    if response_schema is not None:
        config_kwargs["response_mime_type"] = "application/json"
        config_kwargs["response_schema"] = response_schema
    gen_config = types.GenerateContentConfig(**config_kwargs)

    for model_idx, candidate in enumerate(candidates):
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=candidate,
                    contents=prompt,
                    config=gen_config,
                )
                text = (response.text or "").strip()
                if text:
                    return candidate, text
            except Exception as exc:
                last_exc = exc
                msg = str(exc).upper()
                is_not_found = "404" in msg or "NOT_FOUND" in msg
                is_transient = any(
                    token in msg for token in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED")
                )
                if is_not_found:
                    break
                if is_transient and attempt == 0:
                    time.sleep(0.8)
                    continue
                if is_transient and model_idx < len(candidates) - 1:
                    break
                raise GeminiCallError(f"Gemini error ({candidate}): {exc}", retryable=False) from exc

    raise GeminiCallError(
        f"Gemini temporarily unavailable across fallback models: {last_exc}",
        retryable=True,
    )
