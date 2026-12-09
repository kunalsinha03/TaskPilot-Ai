"""Gmail and Google Calendar REST API adapters with OAuth token store support."""

import base64
from email.message import EmailMessage
from typing import Any, Dict, Optional

import httpx

from config import Settings
from memory.oauth_store import OAuthTokenStore
from tools.registry import ToolExecutionError


def resolve_google_token(
    settings: Settings,
    oauth_store: Optional[OAuthTokenStore] = None,
) -> str:
    """Resolve an active Google OAuth access token from env or server-side OAuth store."""
    env_token = settings.google_access_token.strip()
    if env_token:
        return env_token

    if oauth_store is not None:
        stored = oauth_store.get_google_access_token()
        if stored:
            return stored
        if settings.google_client_id and settings.google_client_secret:
            refreshed = oauth_store.refresh_google_access_token(
                settings.google_client_id,
                settings.google_client_secret,
            )
            if refreshed:
                return refreshed

    if settings.google_client_id and settings.google_client_secret:
        raise ToolExecutionError(
            "Google OAuth authorization is required. Connect Google OAuth on the Tools page.",
            retryable=False,
        )

    raise ToolExecutionError(
        "GOOGLE_ACCESS_TOKEN or GOOGLE_CLIENT_ID/GOOGLE_CLIENT_SECRET must be configured in .env.",
        retryable=False,
    )


def execute_gmail(
    tool_input: Dict[str, Any],
    settings: Settings,
    oauth_store: Optional[OAuthTokenStore] = None,
) -> Dict[str, Any]:
    """List recent Gmail messages or send an email via Gmail REST API."""
    token = resolve_google_token(settings, oauth_store)
    action = str(tool_input.get("action") or "list").strip().lower()
    headers = {"Authorization": f"Bearer {token}"}

    try:
        with httpx.Client(timeout=15.0) as client:
            if action == "send":
                to_addr = str(tool_input.get("to") or "").strip()
                subject = str(tool_input.get("subject") or "").strip()
                body = str(tool_input.get("body") or "").strip()
                if not to_addr or not subject or not body:
                    raise ToolExecutionError(
                        "Gmail 'send' requires 'to', 'subject', and 'body'.",
                        retryable=False,
                    )
                msg = EmailMessage()
                msg["To"] = to_addr
                msg["Subject"] = subject
                msg.set_content(body)
                raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
                resp = client.post(
                    "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                    headers=headers,
                    json={"raw": raw},
                )
                resp.raise_for_status()
                return {"action": "send", "message_id": resp.json().get("id")}

            max_results = int(tool_input.get("max_results", 5))
            resp = client.get(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                headers=headers,
                params={"maxResults": max(1, min(max_results, 20))},
            )
            resp.raise_for_status()
            return {"action": "list", "messages": resp.json().get("messages", [])}
    except ToolExecutionError:
        raise
    except httpx.HTTPStatusError as exc:
        retryable = exc.response.status_code >= 500
        raise ToolExecutionError(
            f"Gmail API returned HTTP {exc.response.status_code}.",
            retryable=retryable,
        ) from exc
    except httpx.HTTPError as exc:
        raise ToolExecutionError(f"Gmail network error: {exc}", retryable=True) from exc


def execute_google_calendar(
    tool_input: Dict[str, Any],
    settings: Settings,
    oauth_store: Optional[OAuthTokenStore] = None,
) -> Dict[str, Any]:
    """List upcoming events or create a Google Calendar event."""
    token = resolve_google_token(settings, oauth_store)
    action = str(tool_input.get("action") or "list").strip().lower()
    headers = {"Authorization": f"Bearer {token}"}

    try:
        with httpx.Client(timeout=15.0) as client:
            if action == "create":
                summary = str(tool_input.get("summary") or "").strip()
                start_iso = str(tool_input.get("start") or "").strip()
                end_iso = str(tool_input.get("end") or "").strip()
                if not summary or not start_iso or not end_iso:
                    raise ToolExecutionError(
                        "Calendar 'create' requires 'summary', 'start', and 'end' ISO timestamps.",
                        retryable=False,
                    )
                resp = client.post(
                    "https://www.googleapis.com/calendar/v3/calendars/primary/events",
                    headers=headers,
                    json={
                        "summary": summary,
                        "start": {"dateTime": start_iso},
                        "end": {"dateTime": end_iso},
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                return {"action": "create", "event_id": data.get("id"), "htmlLink": data.get("htmlLink")}

            max_results = int(tool_input.get("max_results", 10))
            resp = client.get(
                "https://www.googleapis.com/calendar/v3/calendars/primary/events",
                headers=headers,
                params={"maxResults": max(1, min(max_results, 25)), "singleEvents": True},
            )
            resp.raise_for_status()
            items = [
                {
                    "id": ev.get("id"),
                    "summary": ev.get("summary"),
                    "start": ev.get("start"),
                    "end": ev.get("end"),
                }
                for ev in resp.json().get("items", [])
            ]
            return {"action": "list", "events": items}
    except ToolExecutionError:
        raise
    except httpx.HTTPStatusError as exc:
        retryable = exc.response.status_code >= 500
        raise ToolExecutionError(
            f"Google Calendar API returned HTTP {exc.response.status_code}.",
            retryable=retryable,
        ) from exc
    except httpx.HTTPError as exc:
        raise ToolExecutionError(f"Google Calendar network error: {exc}", retryable=True) from exc


def test_gmail_connection(
    settings: Settings,
    oauth_store: Optional[OAuthTokenStore] = None,
) -> Dict[str, Any]:
    """Verify live Gmail API access by fetching the authenticated user's profile."""
    token = resolve_google_token(settings, oauth_store)
    with httpx.Client(timeout=15.0) as client:
        resp = client.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        data = resp.json()
        return {"email": data.get("emailAddress"), "messages_total": data.get("messagesTotal")}


def test_google_calendar_connection(
    settings: Settings,
    oauth_store: Optional[OAuthTokenStore] = None,
) -> Dict[str, Any]:
    """Verify live Google Calendar API access by listing the primary calendar."""
    token = resolve_google_token(settings, oauth_store)
    with httpx.Client(timeout=15.0) as client:
        resp = client.get(
            "https://www.googleapis.com/calendar/v3/users/me/calendarList",
            headers={"Authorization": f"Bearer {token}"},
            params={"maxResults": 1},
        )
        resp.raise_for_status()
        items = resp.json().get("items", [])
        return {"calendars_visible": len(items)}
