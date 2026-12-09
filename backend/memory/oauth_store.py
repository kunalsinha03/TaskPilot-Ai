"""Server-side storage for OAuth tokens (never exposed to frontend)."""

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger("taskpilot.oauth_store")


class OAuthTokenStore:
    """Stores Google OAuth access/refresh tokens securely on the backend."""

    def __init__(self, storage_path: Optional[Path] = None):
        self._lock = threading.RLock()
        self._storage_path = storage_path
        self._tokens: Dict[str, Any] = {}
        self._pending_states: set[str] = set()
        if self._storage_path is not None:
            self._load()

    def _load(self) -> None:
        if not self._storage_path or not self._storage_path.exists():
            return
        try:
            self._tokens = json.loads(self._storage_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not load OAuth store, resetting state: %s", exc)
            self._tokens = {}

    def _save(self) -> None:
        if not self._storage_path:
            return
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._storage_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(self._tokens, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        os.replace(tmp_path, self._storage_path)

    def create_state(self, state: str) -> None:
        with self._lock:
            self._pending_states.add(state)

    def consume_state(self, state: str) -> bool:
        with self._lock:
            if state in self._pending_states:
                self._pending_states.remove(state)
                return True
            return False

    def save_google_tokens(self, payload: Dict[str, Any]) -> None:
        with self._lock:
            existing = self._tokens.get("google", {})
            merged = {
                "access_token": payload.get("access_token", existing.get("access_token", "")),
                "refresh_token": payload.get("refresh_token", existing.get("refresh_token", "")),
                "scope": payload.get("scope", existing.get("scope", "")),
                "token_type": payload.get("token_type", existing.get("token_type", "Bearer")),
            }
            self._tokens["google"] = merged
            self._save()

    def get_google_access_token(self) -> str:
        with self._lock:
            return str(self._tokens.get("google", {}).get("access_token", "")).strip()

    def get_google_refresh_token(self) -> str:
        with self._lock:
            return str(self._tokens.get("google", {}).get("refresh_token", "")).strip()

    def refresh_google_access_token(self, client_id: str, client_secret: str) -> Optional[str]:
        refresh_token = self.get_google_refresh_token()
        if not refresh_token or not client_id or not client_secret:
            return None
        try:
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "refresh_token": refresh_token,
                        "grant_type": "refresh_token",
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                self.save_google_tokens(data)
                return str(data.get("access_token", "")).strip() or None
        except httpx.HTTPError as exc:
            logger.warning("Failed to refresh Google OAuth token: %s", exc)
            return None
