"""DuckDuckGo Search (DDGS) web search adapter with rate-limit and error handling."""

from typing import Any, Dict, List

from config import Settings
from tools.registry import ToolExecutionError


def execute_ddgs_search(tool_input: Dict[str, Any], _settings: Settings) -> Dict[str, Any]:
    """Run a live DuckDuckGo web search and return structured title, URL, and snippet results."""
    query = str(tool_input.get("query") or tool_input.get("prompt") or "").strip()
    if not query:
        raise ToolExecutionError("Missing 'query' for web_search tool.", retryable=False)

    try:
        max_results = int(tool_input.get("max_results", 5))
    except (TypeError, ValueError):
        max_results = 5
    max_results = max(1, min(max_results, 10))

    try:
        from ddgs import DDGS
        from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException
    except ImportError as exc:
        raise ToolExecutionError(
            "ddgs package is not installed in backend/.venv.",
            retryable=False,
        ) from exc

    try:
        raw_results = DDGS(timeout=15).text(query, max_results=max_results)
    except RatelimitException as exc:
        raise ToolExecutionError(
            f"DuckDuckGo search rate-limited: {exc}",
            retryable=True,
        ) from exc
    except TimeoutException as exc:
        raise ToolExecutionError(
            f"DuckDuckGo search timed out: {exc}",
            retryable=True,
        ) from exc
    except DDGSException as exc:
        message = str(exc)
        retryable = "ratelimit" in message.lower() or "timeout" in message.lower() or "429" in message
        raise ToolExecutionError(f"DuckDuckGo search error: {message}", retryable=retryable) from exc
    except Exception as exc:
        raise ToolExecutionError(f"Unexpected web search failure: {exc}", retryable=True) from exc

    results: List[Dict[str, str]] = []
    for item in raw_results or []:
        url = str(item.get("href") or item.get("url") or "").strip()
        title = str(item.get("title") or "").strip()
        snippet = str(item.get("body") or item.get("snippet") or "").strip()
        if url or title or snippet:
            results.append({"title": title, "url": url, "snippet": snippet})

    if not results:
        raise ToolExecutionError(
            f"DuckDuckGo returned no results for '{query}'.",
            retryable=True,
        )

    return {
        "provider": "ddgs",
        "query": query,
        "results": results,
    }


def test_ddgs_connection(settings: Settings) -> Dict[str, Any]:
    """Verify live DuckDuckGo search connectivity without an API key."""
    data = execute_ddgs_search({"query": "LangGraph Python", "max_results": 2}, settings)
    return {
        "provider": "ddgs",
        "results_returned": len(data.get("results", [])),
        "sample_title": data["results"][0]["title"] if data.get("results") else "",
    }
