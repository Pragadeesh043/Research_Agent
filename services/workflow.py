"""Chat execution shared by Streamlit and the HTTP API."""
from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from time import monotonic

from langgraph.types import Command
from pydantic import ValidationError

from agents.researcher_agent import TOOLS
from graph import graph
from .chat_state import make_payload, save_completed_report
from tools import research_db as db
from tools.document_loader import load_uploaded_documents
from tools.research_mcp import fetch_saved_report
from tools.research_coverage import MAX_RESEARCH_OBJECTIVES
from utils.workflow_runtime import approval_decision, log_stream_event


class UnknownChat(LookupError):
    pass


class UnknownDocument(LookupError):
    pass


class UnknownReport(LookupError):
    pass


class ChatConflict(RuntimeError):
    pass


@dataclass
class TurnResult:
    answer: str | None
    approval: dict | None
    activity: list[str]


thread_locks = defaultdict(Lock)


def config(chat_id: str) -> dict:
    return {'configurable': {'thread_id': chat_id, 'report_thread_id': chat_id},
            'recursion_limit': 60}


def snapshot(chat_id: str):
    return graph.get_state(config(chat_id))


def require_chat(chat_id: str) -> None:
    if not db.chat_exists(chat_id):
        raise UnknownChat('Chat not found.')


@contextmanager
def chat_lock(chat_id: str) -> Iterator[None]:
    require_chat(chat_id)
    lock = thread_locks[chat_id]
    if not lock.acquire(blocking=False):
        raise ChatConflict('This conversation is already running.')
    try:
        yield
    finally:
        lock.release()


def pending_approval(state) -> dict | None:
    if not state.interrupts:
        return None
    interruption = state.interrupts[0]
    return {'interrupt_id': interruption.id, 'name': interruption.value['name'],
            'args': interruption.value['args'], 'deadline': interruption.value['deadline']}


def edit_document(chat_id: str, name: str, content: bytes | None) -> None:
    validate_document_name(name)
    with chat_lock(chat_id):
        if snapshot(chat_id).interrupts:
            raise ChatConflict('Resolve the pending approval before changing documents.')
        documents = db.chat_documents(chat_id)
        if content is None:
            if name not in documents:
                raise UnknownDocument('Document not found.')
        else:
            if name not in documents and len(documents) >= 5:
                raise ValueError('This chat can have at most five documents.')
            load_uploaded_documents([(name, content)])
        db.update_chat_document(chat_id, name, content)


def validate_document_name(name: str) -> None:
    if not name or Path(name).name != name or '/' in name or '\\' in name or '\0' in name:
        raise ValueError('Expected a filename without a path.')


def _decision(pending: dict, decision: dict) -> dict:
    decision = approval_decision(pending, decision)
    if decision['action'] != 'edit':
        return decision
    args = decision.get('args')
    if not isinstance(args, dict):
        raise ValueError('Edit requires replacement arguments.')
    if pending['name'] == 'parallel_web_research':
        queries = args.get('queries')
        if not isinstance(queries, list) or not 1 <= len(queries) <= MAX_RESEARCH_OBJECTIVES or not all(
                isinstance(query, str) and query.strip() for query in queries):
            raise ValueError(f'Provide 1–{MAX_RESEARCH_OBJECTIVES} nonempty search queries.')
        return {**decision, 'args': {'queries': queries}}
    try:
        validated = TOOLS[pending['name']].args_schema.model_validate(args)
    except (KeyError, ValidationError) as exc:
        raise ValueError('Invalid replacement tool arguments.') from exc
    return {**decision, 'args': validated.model_dump()}


def advance_chat(chat_id: str, query: str = '', *,
                 interrupt_id: str | None = None, decision: dict | None = None,
                 additions: dict[str, bytes] | None = None,
                 removals: list[str] | None = None,
                 on_start: Callable[[], None] | None = None,
                 on_progress: Callable[[str], None] | None = None,
                 verbose: bool = False) -> TurnResult:
    with chat_lock(chat_id):
        current = snapshot(chat_id)
        pending = pending_approval(current)
        if interrupt_id is not None:
            if pending is None or pending['interrupt_id'] != interrupt_id:
                raise ChatConflict('The approval is stale or already resolved.')
            validated = _decision(pending, decision or {'action': 'reject'})
            query = current.values['query']
            trace = db.pending_trace(chat_id, interrupt_id)
            trace.append(f"Tool decision: {validated['action'].capitalize()}")
            payload = Command(resume=validated)
        else:
            if pending:
                raise ChatConflict('Resolve the pending approval before starting another turn.')
            query = query.strip()
            if not query:
                raise ValueError('A question is required.')
            documents = db.chat_documents(chat_id)
            for name in removals or ():
                validate_document_name(name)
                documents.pop(name, None)
            for name, content in (additions or {}).items():
                validate_document_name(name)
                documents[name] = content
            if len(documents) > 5:
                raise ValueError('This chat can have at most five documents.')
            payload = make_payload(query, uploaded_documents=list(documents.items()),
                                   thread_id=chat_id, scope_reports=True)
            db.start_chat_turn(chat_id, query, documents)
            if on_start:
                on_start()
            trace = []
        return _advance(chat_id, payload, query, trace, on_progress, verbose)


def _advance(chat_id, payload, query, trace, on_progress, verbose) -> TurnResult:
    started = monotonic()
    for mode, event in graph.stream(payload, config=config(chat_id),
                                    stream_mode=['updates', 'checkpoints']):
        log_stream_event(mode, event, verbose=verbose)
        if mode != 'updates':
            continue
        for node, update in event.items():
            detail = _activity(node, update, started)
            trace.append(detail)
            if on_progress:
                on_progress(detail)
    current = snapshot(chat_id)
    pending = pending_approval(current)
    if pending:
        db.save_pending_trace(chat_id, pending['interrupt_id'], trace)
        return TurnResult(None, pending, trace)
    if current.next:
        raise RuntimeError('Workflow paused unexpectedly.')
    answer = current.values.get('final_output', '')
    db.record_turn(chat_id, query, answer, trace)
    return TurnResult(answer, None, trace)


def _activity(node, update, started: float) -> str:
    if node == '__interrupt__':
        return 'Paused for tool approval'
    detail = f'{node} · {monotonic() - started:.1f}s since start or resume'
    if not isinstance(update, dict):
        return detail
    if update.get('delegation'):
        detail += f" · {update['delegation']}"
    if update.get('approval_status') == 'expired':
        detail += ' · Approval expired'
    if 'research_sources' in update:
        detail += f" · {len(update['research_sources'])} source records"
    if 'covered_objectives' in update:
        covered = len(update['covered_objectives'])
        total = covered + len(update.get('coverage_gaps', []))
        detail += f' · {covered}/{total} research objectives drafted'
    if node == 'reviewer':
        detail += ' · approved' if update.get('is_approved') else ' · revision requested'
        feedback = update.get('review_feedback', '').strip()
        if feedback:
            detail += '\n' + feedback[:500]
    if node == 'planner' and update.get('plan'):
        detail += '\nPlan: ' + update['plan'][:500]
    return detail


def save_report(chat_id: str) -> str:
    with chat_lock(chat_id):
        return save_completed_report(chat_id)


def display_saved_report(chat_id: str, report_id: str) -> None:
    with chat_lock(chat_id):
        if snapshot(chat_id).interrupts:
            raise ChatConflict('Resolve the pending approval before opening a report.')
        report = fetch_saved_report(report_id)
        if report is None:
            raise UnknownReport('Report not found.')
        db.record_turn(chat_id, f'/report {report_id}', report['report'], ['Read saved report through MCP'])
