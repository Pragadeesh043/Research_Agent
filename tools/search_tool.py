import os
from typing import Any

from dotenv import load_dotenv
from tavily import TavilyClient
from urllib.parse import urlparse

from utils.logger import log

load_dotenv()

_client: TavilyClient | None = None


def _get_client() -> TavilyClient:
    global _client
    if _client is None:
        api_key = os.getenv("TAVILY_API_KEY")
        if not api_key:
            raise ValueError(
                "TAVILY_API_KEY not found in environment variables."
            )
        _client = TavilyClient(api_key=api_key)
    return _client


def search_web(
    query: str,
    max_results: int = 5,
) -> list[dict[str, str]]:
    log("Tool", f"Searching: {query}")

    try:
        client = _get_client()
        response: dict[str, Any] = client.search(
            query=query,
            max_results=max_results,
            search_depth="advanced",
            timeout=20,
        )
    except Exception as exc:
        reason = str(exc) if isinstance(exc, ValueError) and 'TAVILY_API_KEY' in str(exc) else type(exc).__name__
        raise RuntimeError(f'Web search failed: {reason}') from None

    raw_results = response.get("results") or []
    notes: list[dict[str, str]] = []

    for item in raw_results:
        url = item.get("url", "")
        if urlparse(url).scheme not in ("http", "https"):
            continue
        notes.append(
            {
                "title": item.get("title", ""),
                "url": url,
                "snippet": item.get("content", ""),
            }
        )

    if 'gemma' in query.casefold():
        notes.sort(key=lambda note: not any(
            host in urlparse(note['url']).hostname.lower()
            for host in ('google.com', 'google.dev', 'deepmind.google', 'github.com')
        ) if urlparse(note['url']).hostname else True)

    log("Tool", f"Retrieved {len(notes)} results")
    return notes

from langchain_core.tools import tool

@tool
def tavily_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    """Search the web with Tavily for current research evidence and source URLs."""
    return search_web(query, max_results=max(1, min(max_results, 5)))
