"""Safe Playwright browser automation adapter with SSRF protection."""

import ipaddress
import socket
from typing import Any, Dict
from urllib.parse import urlparse

from config import Settings
from tools.registry import ToolExecutionError


def validate_public_url(raw_url: str) -> str:
    """Ensure URL is http/https and does not target private, loopback, or link-local hosts."""
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ToolExecutionError(
            "Browser automation requires a valid http:// or https:// URL.",
            retryable=False,
        )

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or hostname in {"localhost", "127.0.0.1", "::1"}:
        raise ToolExecutionError(
            "Blocked access to local/loopback address for security.",
            retryable=False,
        )

    try:
        addr_infos = socket.getaddrinfo(hostname, None)
        for info in addr_infos:
            ip_str = info[4][0]
            ip_obj = ipaddress.ip_address(ip_str)
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_reserved
                or ip_obj.is_multicast
            ):
                raise ToolExecutionError(
                    "Blocked access to private or internal network address.",
                    retryable=False,
                )
    except ToolExecutionError:
        raise
    except socket.gaierror as exc:
        raise ToolExecutionError(
            f"Could not resolve hostname '{hostname}': {exc}",
            retryable=True,
        ) from exc

    return url


def execute_browser_automation(tool_input: Dict[str, Any], _settings: Settings) -> Dict[str, Any]:
    """Navigate to a validated public URL via Playwright and extract page title + text."""
    raw_url = str(tool_input.get("url") or "").strip()
    if not raw_url:
        raise ToolExecutionError("Missing 'url' for browser_automation tool.", retryable=False)

    safe_url = validate_public_url(raw_url)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ToolExecutionError(
            "Playwright is not installed in backend/.venv. Install 'playwright' and run 'playwright install chromium' to enable browser automation.",
            retryable=False,
        ) from exc

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.goto(safe_url, wait_until="domcontentloaded", timeout=20000)
                title = page.title()
                text_excerpt = page.inner_text("body")[:3000]
            finally:
                browser.close()
    except Exception as exc:
        raise ToolExecutionError(f"Browser navigation failed: {exc}", retryable=True) from exc

    return {
        "url": safe_url,
        "title": title,
        "excerpt": text_excerpt.strip(),
    }


def test_playwright_connection() -> Dict[str, Any]:
    """Verify Playwright and Chromium launch and render a minimal HTML page."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise ToolExecutionError(
            "Playwright package is not installed in backend/.venv.",
            retryable=False,
        ) from exc

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.set_content("<html><head><title>TaskPilot Probe</title></head><body>OK</body></html>")
                title = page.title()
            finally:
                browser.close()
        return {"engine": "chromium", "probe_title": title}
    except Exception as exc:
        raise ToolExecutionError(
            f"Playwright Chromium launch failed: {exc}",
            retryable=False,
        ) from exc
