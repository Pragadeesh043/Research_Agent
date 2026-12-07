"""Run a local workflow audit without touching the chat or research ledger."""
import argparse
from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
import tempfile
import time
from uuid import uuid4
from unittest.mock import patch

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

import graph as workflow
from main import make_payload
from models.ollama_models import reasoning_model, writing_model
from tools import research_db as db


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / 'fastapi-handbook.md'
CASES = [
    ('postgres', 'explain in depth about the postgres sql and how does it differ from sql lite in detail.', False, 'reject'),
    ('comparison-http', 'Explain in depth how TCP differs from UDP, including tradeoffs and use cases.', False, 'reject'),
    ('comparison-data', 'Compare stacks and queues in detail, with practical examples.', False, 'reject'),
    ('ffmpeg', 'Explain in depth what changed over the years in FFmpeg.', False, 'approve'),
    ('general', 'Explain in brief why CPUs rarely sustain 6 GHz.', False, 'reject'),
    ('follow-up', 'Why is sustaining that speed harder with all cores active?', False, 'reject'),
    ('lookup', 'Using the attached handbook, explain flush, commit, rollback and refresh in SQLAlchemy.', True, 'reject'),
    ('summary', 'Summarize the entire attached FastAPI handbook in eight bullets from basics through deployment and operations.', True, 'reject'),
    ('missing', 'Using only the attached handbook, what is the access code for the lunar station?', True, 'reject'),
    ('web-reject', 'What changed in Python recently? Cover language and performance changes.', False, 'reject'),
    ('web-edit', 'What changed in Python recently? Cover language and performance changes.', False, 'edit'),
]
DIRECT = {'postgres', 'comparison-http', 'comparison-data', 'general', 'follow-up', 'lookup', 'summary'}


def run_case(graph, thread, case):
    label, query, upload, action = case
    config = {'configurable': {'thread_id': thread}, 'recursion_limit': 60}
    payload = make_payload(query, uploaded_documents=[(BOOK.name, BOOK.read_bytes())] if upload else [],
                           thread_id=thread)
    start = time.monotonic()
    nodes = []
    interrupts = []
    print(f'\n### {label}\nQuery: {query}', flush=True)
    while True:
        for event in graph.stream(payload, config, stream_mode='updates'):
            nodes.extend(event)
            print('EVENT:', ', '.join(event), flush=True)
            for node in ('planner', 'reviewer'):
                update = event.get(node)
                if update:
                    print({key: update[key] for key in ('is_simple', 'research_tasks', 'is_approved',
                          'revision_count', 'review_feedback', 'revision_needs_research') if key in update}, flush=True)
        snapshot = graph.get_state(config)
        if not snapshot.interrupts:
            if snapshot.next:
                raise RuntimeError(f'Incomplete graph: {snapshot.next}')
            break
        pending = snapshot.interrupts[0].value
        interrupts.append(pending.get('name'))
        print('INTERRUPT:', pending, 'decision:', action, flush=True)
        decision = {'action': action}
        if action == 'edit':
            search = 'Python latest stable release official python.org what is new'
            decision['args'] = ({'queries': [search]} if pending['name'] == 'parallel_web_research'
                                else {'query': search, 'max_results': 4})
        payload = Command(resume=decision)
    result = snapshot.values
    answer = result.get('final_output', '')
    db.record_turn(thread, query, answer)
    print('SOURCES:', [(s.get('title'), s.get('url')) for s in result.get('research_sources', [])])
    print('ELAPSED:', round(time.monotonic() - start, 1), 'seconds')
    print('FINAL:', answer, flush=True)
    if label in DIRECT:
        route_ok = 'writer' in nodes and not interrupts and not {'researcher', 'parallel_search'}.intersection(nodes)
    elif label == 'missing':
        route_ok = 'no_evidence' in nodes and not interrupts
    else:
        route_ok = any(name in ('parallel_web_research', 'tavily_search') for name in interrupts)
    if label == 'web-reject':
        output_ok = 'declined' in answer and 'parallel_search' not in nodes and not result.get('research_sources')
    elif label == 'missing':
        output_ok = 'uploaded documents' in answer and not result.get('research_sources')
    else:
        output_ok = bool(answer and result.get('is_approved'))
        if action in ('edit', 'approve'):
            output_ok = output_ok and bool(result.get('research_sources'))
    print(f'CHECK [{label}]: route={route_ok} output={output_ok}', flush=True)
    return route_ok and output_ok


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('cases', nargs='*')
    args = parser.parse_args()
    unknown = set(args.cases) - {case[0] for case in CASES}
    if unknown:
        parser.error('unknown cases: ' + ', '.join(sorted(unknown)))
    print(f'MODELS: reasoning={reasoning_model.primary.model}, writing={writing_model.primary.model}, '
          f'fallback={writing_model.fallback.model if writing_model.fallback else "none"}', flush=True)
    failures = []
    with tempfile.TemporaryDirectory() as tmp, ExitStack() as resources:
        conn = resources.enter_context(closing(sqlite3.connect(':memory:', check_same_thread=False)))
        connect = db.connect

        def tracked_connect():
            return resources.enter_context(closing(connect()))

        resources.enter_context(patch.object(db, 'connect', tracked_connect))
        with patch.object(db, 'DB_PATH', Path(tmp) / 'reports.sqlite3'), patch.object(db, 'RESEARCH_DIR', Path(tmp) / 'files'):
            graph = workflow.builder.compile(checkpointer=SqliteSaver(conn))
            thread = str(uuid4())
            for case in CASES:
                if args.cases and case[0] not in args.cases:
                    continue
                try:
                    if not run_case(graph, thread if case[0] in ('general', 'follow-up') else str(uuid4()), case):
                        failures.append(case[0])
                except Exception as exc:
                    print(f'ERROR [{case[0]}]: {type(exc).__name__}: {exc}', flush=True)
                    failures.append(case[0])
    print('Failed cases:', ', '.join(failures) or 'none')
    raise SystemExit(bool(failures))
