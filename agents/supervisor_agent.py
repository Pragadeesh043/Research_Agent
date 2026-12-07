"""Bounded supervisor decisions based on observable evidence and approval state."""
import re
from uuid import uuid4

from langchain_core.messages import AIMessage


CURRENT_TERMS = re.compile(
    r"\b(latest|recent(?:ly)?|current(?:ly)?|today|now|this year|highest ranked|best right now|newest)\b",
    re.IGNORECASE,
)

BRIEF_EXPLANATION = re.compile(r"\b(brief|briefly|in short|simple terms)\b", re.IGNORECASE)
EXPLANATION_REQUEST = re.compile(r"\b(why|how|explain)\b", re.IGNORECASE)
SOURCE_REQUEST = re.compile(r"\b(research|source|sources|cite|citation|verify|evidence)\b", re.IGNORECASE)


def needs_current_evidence(query: str) -> bool:
    return bool(CURRENT_TERMS.search(query))


def is_brief_general_explanation(query: str) -> bool:
    """Allow a short, stable explanation to use model knowledge."""
    return (bool(BRIEF_EXPLANATION.search(query))
            and bool(EXPLANATION_REQUEST.search(query))
            and not needs_current_evidence(query)
            and not SOURCE_REQUEST.search(query))


def has_relevant_source(query: str, sources: list[dict]) -> bool:
    """Require a source about the named subject, not merely any search hit."""
    terms = set(re.findall(r'[a-z0-9]{4,}', query.casefold()))
    terms -= {'what', 'whats', 'latest', 'recent', 'current', 'open', 'source',
              'model', 'models', 'pros', 'cons', 'about', 'which', 'best', 'ranked'}
    if not terms:
        return bool(sources)
    for source in sources:
        title = source.get('title', '').casefold()
        url = source.get('url', '').casefold()
        if any(term in title or term in url for term in terms):
            return True
    return False


def supervisor_agent(state: dict) -> dict:
    """Require one direct web search before drafting a current claim."""
    if (
        needs_current_evidence(state.get("query", ""))
        and not state.get('document_chunks')
        and not has_relevant_source(state.get('query', ''), state.get('research_sources', []))
        and state.get("web_approval") is not False
        and not state.get("supervisor_search_requested")
    ):
        print("[SUPERVISOR] Current claim needs web evidence; requesting a focused search.", flush=True)
        return {
            "supervisor_search_requested": True,
            "messages": [AIMessage(content="", tool_calls=[{
                "name": "tavily_search",
                "args": {"query": state["query"] + " official release documentation", "max_results": 5},
                "id": str(uuid4()),
            }])],
        }
    print("[SUPERVISOR] Passing collected evidence to writer.", flush=True)
    return {}


def route_supervisor(state: dict) -> str:
    last = state.get("messages", [])[-1:] or [None]
    if state.get("supervisor_search_requested") and getattr(last[0], "tool_calls", None):
        return "approval"
    if (not state.get('is_simple') and not is_brief_general_explanation(state.get('query', ''))
            and not state.get('research_sources') and not state.get('document_chunks')
            and not state.get('saved_reports')):
        return 'no_evidence'
    return "writer"
