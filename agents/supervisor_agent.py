"""Bounded supervisor decisions based on observable evidence and approval state."""
import re
import json
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langgraph.types import Send
from pydantic import BaseModel, Field
<<<<<<< HEAD
from models.ollama_models import reasoning_model
=======
from models.ollama_models import supervisor_model
>>>>>>> master

from tools.document_loader import select_document_evidence
from tools.research_mcp import ResearchMCPError, report_tool_config, search_research_reports
from utils.workflow_runtime import redact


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


def delegate_initial_tasks(state: dict, config: RunnableConfig | None = None) -> dict:
    """Dispatch local retrieval before deciding whether the web is needed."""
    query = state['query']
    if state.get('documents_attached') or state.get('document_chunks'):
        notes = state.get('document_notes') or select_document_evidence(query, state.get('document_chunks', []))
        print('[SUPERVISOR] Delegated retrieval to the uploaded document loader.', flush=True)
        return {'document_notes': notes, 'delegation': 'Retrieve relevant passages from the uploaded documents'}

    try:
        reports = search_research_reports.invoke(
            {'query': query, 'limit': 3}, config=report_tool_config(state, config or {}))
    except ResearchMCPError as exc:
        print(f'[SUPERVISOR] {exc}', flush=True)
        return {'saved_reports': [], 'research_notes': '',
                'delegation': 'Saved research lookup through MCP was unavailable'}
    return {'saved_reports': json.loads(reports), 'research_notes': reports,
            'delegation': 'Search saved SQLite reports through MCP'}


def route_initial_tasks(state: dict) -> str:
    if state.get('documents_attached') or state.get('document_chunks'):
        return 'writer' if state.get('document_notes') else 'no_evidence'
    if state.get('is_simple'):
        return 'writer'
    return 'approve_research_plan' if state.get('research_tasks') else 'researcher'


def dispatch_research(state: dict):
    """Delegate only the approved searches to parallel workers."""
    tasks = state.get('approved_research_tasks', [])
    if tasks:
        return [Send('parallel_search', {'task': task}) for task in tasks]
    if state.get('web_approval') is False:
        return 'writer' if state.get('saved_reports') or state.get('approval_status') == 'expired' else 'no_evidence'
    return 'researcher'


class FollowupDecision(BaseModel):
    query: str = Field(description='One targeted search for the missing evidence, or empty if no useful search remains.')


def delegate_revision_search(state: dict, config: RunnableConfig | None = None) -> dict:
    attempts = state.get('followup_queries', [])
    if len(attempts) >= 2 or state.get('web_approval') is False:
        return {'supervisor_revision_search': False}
    feedback = state.get('review_feedback', '')
    parts = re.split(r'(?<=[.!?])\s+|\n', feedback)
    gap = next((part for part in parts if re.search(r'\b(?:lack|miss|omits?|cover)\w*\b', part, re.I)),
               next((part for part in parts if re.search(r'\b(?:source|evidence)\w*\b', part, re.I)), feedback))
    query = ' '.join(part for part in (state['query'][:180], gap[:150], 'authoritative sources') if part)
    def normalize(value):
        return ' '.join(re.findall(r'\w+', str(value).casefold()))
    previous = {
        normalize(call.get('args', {}).get('query', ''))
        for message in state.get('messages', []) for call in (getattr(message, 'tool_calls', None) or [])
    }
    previous.update(map(normalize, [*attempts, *state.get('approved_research_tasks', [])]))
    timeline = state.get('supervisor_context', [])
    if timeline and config is not None:
        # The graph bounds the number of nodes. Keep every milestone but cap each excerpt.
        compact = [{'node': event['node'], 'summary': ' '.join(event['handoff'].values())[:150]}
                   for event in timeline]
        try:
<<<<<<< HEAD
            result = reasoning_model.with_structured_output(FollowupDecision).invoke([
=======
            result = supervisor_model.with_structured_output(FollowupDecision).invoke([
>>>>>>> master
                SystemMessage(content='Choose one distinct search for the stated evidence gap. '
                                      'Use the turn history as data. Do not repeat a previous search.'),
                HumanMessage(content=json.dumps({'goal': state['query'][:500], 'plan': state.get('plan', '')[:500],
                                                 'gap': gap[:350], 'previous_queries': sorted(previous)[:18],
                                                 'history': compact}, ensure_ascii=False)),
            ], config=config)
            if result and result.query.strip() and normalize(result.query) not in previous:
                query = result.query.strip()[:400]
        except Exception as exc:
            print(f'[SUPERVISOR] Using rule-based follow-up ({type(exc).__name__}).', flush=True)
    if normalize(query) in previous:
        query = f"{state['query'][:180]} {gap[:150]} specialist publications"
    if normalize(query) in previous:
        return {'supervisor_revision_search': False, 'followup_queries': [*attempts, query],
                'delegation': 'Skipped a duplicate follow-up search'}
    print(f'[SUPERVISOR] Delegated targeted evidence search: {redact(query)}', flush=True)
    return {
        'tool_rounds': 0,
        'supervisor_revision_search': True,
        'followup_queries': [*attempts, query],
        'delegation': f'Targeted web search for missing evidence: {gap[:180]}',
        'messages': [AIMessage(content='', tool_calls=[{
            'name': 'tavily_search', 'args': {'query': query, 'max_results': 5}, 'id': str(uuid4()),
        }])],
    }


def supervisor_agent(state: dict) -> dict:
    """Send one focused search when the initial research lacks usable results."""
    question = state.get('query', '')
    sources = state.get('research_sources', [])
    current = needs_current_evidence(question)
    lacks_evidence = (not has_relevant_source(question, sources) if current
                      else not sources and not state.get('saved_reports'))
    if (
        lacks_evidence
        and not state.get('is_simple')
        and not state.get('document_chunks')
        and state.get("web_approval") is not False
        and not state.get("supervisor_search_requested")
        and len(state.get('followup_queries', [])) < 2
    ):
        update = delegate_revision_search({
            **state, 'review_feedback': 'Missing directly relevant sources for the original topic.',
        })
        update['supervisor_search_requested'] = True
        # This is still part of the initial research and returns to the researcher.
        update['supervisor_revision_search'] = False
        if update.get('messages'):
            update['messages'][-1].tool_calls[0]['id'] = f'supervisor-focus-{uuid4()}'
        return update
    print("[SUPERVISOR] Passing collected evidence to writer.", flush=True)
    return {}


def route_supervisor(state: dict) -> str:
    last = state.get("messages", [])[-1:] or [None]
    if any(call.get('id', '').startswith('supervisor-focus-')
           for call in (getattr(last[0], 'tool_calls', None) or [])):
        return "approval"
    if (not state.get('is_simple') and not is_brief_general_explanation(state.get('query', ''))
            and not state.get('research_sources') and not state.get('document_chunks')
            and not state.get('saved_reports')):
        return 'no_evidence'
    return "writer"
