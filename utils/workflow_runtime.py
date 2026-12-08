"""Shared approval deadlines and bounded handoff summaries."""
import json
import re
import time
from contextvars import ContextVar

APPROVAL_SECONDS = 30
MODEL_CALLS: ContextVar[list[dict] | None] = ContextVar('model_calls', default=None)
FIELDS = (
    'query', 'plan', 'research_tasks', 'approved_research_tasks', 'approved_calls', 'delegation',
    'document_notes', 'saved_reports', 'research_notes', 'research_sources',
    'parallel_results', 'draft', 'draft_sources', 'coverage_gaps', 'covered_objectives',
    'review_feedback', 'is_approved', 'approval_status', 'web_search_failed', 'final_output',
)
SECRET = re.compile(
    r'(?i)(?:tavily_api_key|api[_ -]?key|access[_ -]?token|authorization|password|secret)'
    r'["\']?\s*[:=]\s*(?:bearer\s+)?["\']?[^\s,"\'}]+|\b(?:tvly-[\w-]+|Bearer\s+[\w.-]+)'
)

def redact(text: str) -> str:
    text = re.sub(r'<think>.*?(?:</think>|$)', '[reasoning omitted]', text, flags=re.I | re.S)
    return SECRET.sub('[redacted]', text)


def handoff(update: dict, limit: int = 320) -> dict:
    fields = {key: update[key] for key in FIELDS if key in update and update[key] not in ('', [], None)}
    if update.get('messages'):
        fields['messages'] = [
            {'type': msg.type,
             'content': msg.content if isinstance(msg.content, str) else [
                 part for part in msg.content
                 if isinstance(part, str) or (isinstance(part, dict) and part.get('type') == 'text')
             ],
             'tool_calls': getattr(msg, 'tool_calls', [])}
            for msg in update['messages'][-3:]
        ]
    return {key: redact(json.dumps(value, ensure_ascii=False, default=str))[:limit]
            for key, value in fields.items()}


def log_stream_event(mode: str, event: dict, *, verbose: bool = False) -> None:
    if mode == 'checkpoints':
        print('[ROUTE] Next:', ', '.join(event.get('next', [])) or 'END', flush=True)
        return
    for node, update in event.items():
        if node != '__interrupt__' and isinstance(update, dict):
            data = handoff(update, 1500 if verbose else 250)
            print(f'[HANDOFF] {node}: {json.dumps(data, ensure_ascii=False)}', flush=True)


def prepare_approval(_state: dict) -> dict:
    return {'approval_deadline': time.time() + APPROVAL_SECONDS}


def approval_decision(pending: dict, decision: dict | None) -> dict:
    deadline = pending.get('deadline')
    if deadline is None or time.time() >= deadline:
        return {'action': 'expired', 'feedback': 'Web approval expired.'}
    return decision if isinstance(decision, dict) else {'action': 'reject'}
