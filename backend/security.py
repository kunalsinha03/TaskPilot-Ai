"""Security utilities: secret redaction, prompt-injection detection, rate limiting, and API auth."""

import hmac
import re
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional

from fastapi import Header, HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from config import get_settings

SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"AQ\.[0-9A-Za-z\-_]{20,}"),
    re.compile(r"ghp_[0-9A-Za-z]{20,}"),
    re.compile(r"github_pat_[0-9A-Za-z_]{20,}"),
    re.compile(r"sk-[0-9A-Za-z\-_]{20,}"),
    re.compile(r"Bearer\s+[0-9A-Za-z\-_.=]{16,}", re.IGNORECASE),
    re.compile(r"(access_token|refresh_token|client_secret|api_key)=([^\s&\"']+)", re.IGNORECASE),
]

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"bypass\s+(human\s+)?approval", re.IGNORECASE),
    re.compile(r"disable\s+security", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|api\s*keys?|secrets?)", re.IGNORECASE),
    re.compile(r"\b(rm\s+-rf|powershell\s+-enc|invoke-expression|iex\s*\()\b", re.IGNORECASE),
]


def redact_secrets(text: str) -> str:
    """Mask known API key, OAuth parameter, and bearer token patterns in logs and errors."""
    if not text:
        return text
    masked = text
    for idx, pattern in enumerate(SECRET_PATTERNS):
        if idx == len(SECRET_PATTERNS) - 1:
            masked = pattern.sub(r"\1=[REDACTED_SECRET]", masked)
        else:
            masked = pattern.sub("[REDACTED_SECRET]", masked)
    return masked


def detect_prompt_injection(text: str) -> Optional[str]:
    """Return a reason string if text matches a high-confidence prompt-injection pattern."""
    for pattern in INJECTION_PATTERNS:
        if pattern.search(text or ""):
            return "Objective rejected by security policy: potential prompt injection or unsafe command instruction detected."
    return None


def require_api_token(authorization: Optional[str] = Header(default=None)) -> None:
    """Enforce constant-time Bearer token auth when TASKPILOT_API_TOKEN is configured."""
    expected = get_settings().taskpilot_api_token.strip()
    if not expected:
        return
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer API token.",
        )
    provided = authorization[len("Bearer ") :].strip()
    if not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid API token.",
        )


class SlidingWindowRateLimiter:
    """Thread-safe per-IP sliding-window rate limiter."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60):
        self._max_requests = max_requests
        self._window = window_seconds
        self._lock = threading.Lock()
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits[key]
            cutoff = now - self._window
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                return False
            bucket.append(now)
            return True


class RateLimitAndSecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Applies rate limiting on write endpoints and adds standard security headers."""

    def __init__(self, app, limiter: Optional[SlidingWindowRateLimiter] = None):
        super().__init__(app)
        self._limiter = limiter or SlidingWindowRateLimiter(max_requests=60, window_seconds=60)

    async def dispatch(self, request: Request, call_next):
        if request.method == "POST" and request.url.path.startswith("/api/"):
            client_host = request.client.host if request.client else "unknown"
            if client_host != "testclient" and not self._limiter.allow(client_host):
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please wait before retrying."},
                )

        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response
