"""Run the research graph and capture inputs for the separate Ragas judge."""
import argparse
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent


def capture_case(graph, case: dict, *, approve_web: bool) -> tuple[dict, dict]:
    from langgraph.types import Command
    from services.chat_state import make_payload

    query = case['user_input']
    thread_id = str(uuid4())
    files = [('handbook.md', case['document'].encode())] if 'document' in case else []
    payload = make_payload(query, uploaded_documents=files, thread_id=thread_id, scope_reports=True)
    config = {'configurable': {'thread_id': thread_id, 'report_thread_id': thread_id,
                               'capture_evaluation': True}, 'recursion_limit': 60}
    trace = {'id': case['id'], 'nodes': [], 'drafts': [], 'reviews': [], 'decisions': []}
    while True:
        for event in graph.stream(payload, config=config, stream_mode='updates'):
            for node, update in event.items():
                trace['nodes'].append(node)
                if node == 'writer':
                    trace['drafts'].append({
                        'response': update.get('draft', ''),
                        'retrieved_contexts': update.get('evaluation_evidence', []),
                        'coverage_gaps': update.get('coverage_gaps', []),
                    })
                elif node == 'reviewer':
                    trace['reviews'].append({key: update[key] for key in
                        ('is_approved', 'review_feedback', 'revision_count', 'revision_needs_research')
                        if key in update})
        snapshot = graph.get_state(config)
        if not snapshot.interrupts:
            break
        interrupt = snapshot.interrupts[0].value
        decision = 'approve' if approve_web and interrupt['name'] in {
            'tavily_search', 'parallel_web_research',
        } else 'reject'
        trace['decisions'].append({'tool': interrupt['name'], 'action': decision})
        payload = Command(resume={'action': decision})

    answer = snapshot.values.get('final_output')
    if snapshot.next or not answer:
        raise RuntimeError('Workflow did not produce a final answer.')
    trace['final_output'] = answer
    trace['approved'] = snapshot.values.get('is_approved', False)
    trace['model_usage'] = snapshot.values.get('model_usage', [])
    contexts = trace['drafts'][-1]['retrieved_contexts'] if trace['drafts'] else []
    row = {'id': case['id'], 'user_input': query, 'reference': case['reference'],
           'response': answer, 'retrieved_contexts': contexts}
    return row, trace


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, default=ROOT / 'workflow_cases.jsonl')
    parser.add_argument('--approve-web', action='store_true', help='Allow live web searches for this run.')
    parser.add_argument('--run-id', help='Write capture artifacts to a named results subdirectory.')
    args = parser.parse_args()
    try:
        cases = [json.loads(line) for line in args.cases.read_text(encoding='utf-8-sig').splitlines()
                 if line.strip()]
        if not cases or any(
            not isinstance(case, dict) or any(
                not isinstance(case.get(key), str) or not case[key].strip()
                for key in ('id', 'user_input', 'reference')
            ) or not isinstance(case.get('document', ''), str)
            for case in cases
        ) or len({case['id'] for case in cases}) != len(cases):
            raise ValueError('Provide uniquely named cases with a question, reference, and optional document text.')
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    sys.path.insert(0, str(ROOT.parent))
    from langgraph.checkpoint.memory import InMemorySaver
    from graph import builder
    from tools import research_db

    results = ROOT / 'results'
    if args.run_id:
        if not all(char.isascii() and (char.isalnum() or char in '-_') for char in args.run_id):
            parser.error('Run ID must contain only letters, numbers, hyphens, or underscores.')
        results /= args.run_id
    results.mkdir(parents=True, exist_ok=True)
    stamp = args.run_id or datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    samples = results / f'{stamp}-samples.jsonl'
    first_drafts = results / f'{stamp}-first-drafts.jsonl'
    traces = results / f'{stamp}-traces.jsonl'
    old_db = research_db.DB_PATH
    errors = 0
    with tempfile.TemporaryDirectory(dir=results) as directory:
        research_db.DB_PATH = Path(directory) / 'research.sqlite3'
        try:
            graph = builder.compile(checkpointer=InMemorySaver())
            with (samples.open('w', encoding='utf-8') as sample_file,
                  first_drafts.open('w', encoding='utf-8') as draft_file,
                  traces.open('w', encoding='utf-8') as trace_file):
                for case in cases:
                    try:
                        row, trace = capture_case(graph, case, approve_web=args.approve_web)
                        sample_file.write(json.dumps(row, ensure_ascii=False) + '\n')
                        sample_file.flush()
                        if trace['drafts'] and trace['drafts'][0]['response'].strip():
                            first = trace['drafts'][0]
                            draft_row = {**row, 'response': first['response'],
                                         'retrieved_contexts': first['retrieved_contexts']}
                            draft_file.write(json.dumps(draft_row, ensure_ascii=False) + '\n')
                            draft_file.flush()
                    except Exception as exc:
                        errors += 1
                        trace = {'id': case['id'], 'error': f'{type(exc).__name__}: {exc}'}
                        print(f"{case['id']}: {trace['error']}", file=sys.stderr)
                    trace_file.write(json.dumps(trace, ensure_ascii=False) + '\n')
                    trace_file.flush()
        finally:
            research_db.DB_PATH = old_db
    print(f'Samples: {samples}\nFirst drafts: {first_drafts}\nTraces: {traces}')
    return int(errors > 0)


if __name__ == '__main__':
    raise SystemExit(main())
