"""Terminal entry point with approval before web research."""
<<<<<<< HEAD
import msvcrt
=======
>>>>>>> master
import json
import argparse
import os
import sys
import time
<<<<<<< HEAD
from langgraph.types import Command, Overwrite
from langchain_core.messages import RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from graph import graph
from utils.callbacks import TerminalCallbackHandler
from agents.researcher_agent import TOOLS
from tools.document_loader import load_documents, load_uploaded_documents
from tools.research_db import (
    active_thread, new_thread, record_turn, conversation_history, reset_context_boundary,
)#migrate_legacy
from tools.research_mcp import ResearchMCPError, discover_mcp_tools, open_saved_report, save_research_report
=======
from langgraph.types import Command
from graph import graph
from utils.callbacks import TerminalCallbackHandler
from agents.researcher_agent import TOOLS
from services.chat_state import make_payload, save_completed_report
from tools.research_db import (
    active_thread, new_thread, record_turn, conversation_history,
)#migrate_legacy
from tools.research_mcp import ResearchMCPError, discover_mcp_tools, open_saved_report
>>>>>>> master
from utils.workflow_runtime import approval_decision, log_stream_event, redact


def timed_input(prompt, deadline):
    if deadline is None or time.time() >= deadline:
        return None
    print(prompt, end='', flush=True)
    if os.name == 'nt' and sys.stdin.isatty():
<<<<<<< HEAD
=======
        import msvcrt
>>>>>>> master
        chars = []
        while time.time() < deadline:
            if not msvcrt.kbhit():
                time.sleep(0.05)
                continue
            char = msvcrt.getwch()
            if char == '\x03':
                raise KeyboardInterrupt
            if char in ('\r', '\n'):
                print()
                return ''.join(chars)
            if char in ('\x00', '\xe0'):
                msvcrt.getwch()
            elif char == '\b' and chars:
                chars.pop()
                print('\b \b', end='', flush=True)
            elif char.isprintable():
                chars.append(char)
                print(char, end='', flush=True)
    elif os.name != 'nt':
        import select
        ready, _, _ = select.select([sys.stdin], [], [], max(0, deadline - time.time()))
        if ready:
            return sys.stdin.readline().rstrip('\r\n') or None
    else:
        # Windows pipes cannot be waited on with select. Never block an approval on redirected stdin.
        while time.time() < deadline:
            time.sleep(min(0.1, max(0, deadline - time.time())))
    print()
    return None


def ask_approval(pending):
    print('\n[APPROVAL REQUIRED]', pending['name'])
    print(redact(json.dumps(pending['args'], indent=2, ensure_ascii=False)))
    deadline = pending.get('deadline')
    while True:
        remaining = max(0, int((deadline or 0) - time.time() + 0.999))
        answer = timed_input(f'[a] Approve  [e] Edit  [r] Reject ({remaining}s): ', deadline)
        if answer is None:
            print('[APPROVAL] Expired.')
            return {'action': 'expired'}
        choice = answer.strip().lower()
        if choice == 'a':
            return approval_decision(pending, {'action': 'approve'})
        if choice == 'r':
            return approval_decision(pending, {'action': 'reject'})
        if choice == 'e':
            try:
                edited = timed_input('Enter complete replacement arguments as JSON: ', deadline)
                if edited is None:
                    print('[APPROVAL] Expired.')
                    return {'action': 'expired'}
                args = json.loads(edited)
                if not isinstance(args, dict):
                    raise ValueError('Expected a JSON object')
                if pending['name'] == 'parallel_web_research':
                    queries = args.get('queries')
                    if not isinstance(queries, list) or not 1 <= len(queries) <= 3 or not all(isinstance(q, str) and q.strip() for q in queries):
                        raise ValueError('Provide 1-3 nonempty query strings in "queries"')
                else:
                    TOOLS[pending['name']].args_schema.model_validate(args)
                return approval_decision(pending, {'action': 'edit', 'args': args})
            except (ValueError, KeyError, TypeError) as exc:
                print('Invalid arguments:', exc)
        else:
            print('Choose a, e or r.')


def _config(thread_id, trace_handoffs=False):
    return {'configurable': {'thread_id': thread_id, 'trace_handoffs': trace_handoffs},
            'callbacks': [TerminalCallbackHandler()], 'recursion_limit': 60}


def _resume_or_stream(payload, config):
    while True:
        for mode, event in graph.stream(payload, config=config, stream_mode=['updates', 'checkpoints']):
            log_stream_event(mode, event, verbose=config['configurable']['trace_handoffs'])
        snapshot = graph.get_state(config)
        print('[GRAPH] Next:', ', '.join(snapshot.next) or 'END')
        if not snapshot.interrupts:
            if snapshot.next:
                raise RuntimeError('Graph stopped without an approval interrupt')
            return snapshot.values.get('final_output', '')
        payload = Command(resume=ask_approval(snapshot.interrupts[0].value))


def resume_pending(thread_id, trace_handoffs=False):
    config = _config(thread_id, trace_handoffs)
    snapshot = graph.get_state(config)
    if not snapshot.interrupts:
        return None
    print(f'[SESSION] Resuming pending approval for {thread_id}')
    answer = _resume_or_stream(Command(resume=ask_approval(snapshot.interrupts[0].value)), config)
    record_turn(thread_id, snapshot.values.get('query', ''), answer)
    return answer


def run(query, documents=None, uploaded_documents=None, thread_id=None, trace_handoffs=False):
    thread_id = thread_id or active_thread()
    config = _config(thread_id, trace_handoffs)
    if graph.get_state(config).interrupts:
        raise RuntimeError('Resume the pending approval before asking another question')
    payload = make_payload(query, documents, uploaded_documents, thread_id)
    answer = _resume_or_stream(payload, config)
    record_turn(thread_id, query, answer)
    return answer


<<<<<<< HEAD
def make_payload(query, documents=None, uploaded_documents=None, thread_id=None, *, scope_reports=False):
    thread_id = thread_id or active_thread()
    chunks = load_documents(documents or []) + load_uploaded_documents(uploaded_documents or [])
    payload = {'query': query, 'document_chunks': chunks,
               'report_thread_id': thread_id if scope_reports else None,
               'documents_attached': bool(documents or uploaded_documents),
               'document_notes': '',
               'plan': '', 'is_simple': False, 'research_notes': '', 'draft': '',
               'is_approved': False, 'review_feedback': '', 'revision_count': 0,
               'final_output': '', 'tool_rounds': 0, 'approved_calls': [],
               'web_approval': None, 'research_sources': [], 'research_saved': False,
               'revision_started': False, 'supervisor_search_requested': False,
               'supervisor_revision_search': False,
               'delegation': '',
               'revision_needs_research': True,
               'research_tasks': [], 'approved_research_tasks': [],
               'saved_reports': [],
               'draft_sources': [],
               'coverage_gaps': [], 'covered_objectives': [],
               'approval_deadline': None, 'approval_status': '', 'followup_queries': [],
               'supervisor_context': Overwrite([]), 'model_usage': Overwrite([]),
               'web_search_failed': False,
               'parallel_results': Overwrite([]),
               'messages': [RemoveMessage(id=REMOVE_ALL_MESSAGES)],
               'chat_history': [{key: turn[key] for key in ('query', 'answer')}
                                for turn in conversation_history(thread_id, 6, for_model=True)]}
    return payload


def reset_context(thread_id):
    """Start a new model context at the current turn without deleting visible history."""
    cleared = make_payload('', thread_id=thread_id)
    cleared['chat_history'] = []
    graph.update_state(_config(thread_id), cleared, as_node='no_evidence')
    reset_context_boundary(thread_id)


def save_last(thread_id):
    snapshot = graph.get_state(_config(thread_id))
    state = snapshot.values or {}
    if snapshot.next or snapshot.interrupts or not state.get('final_output'):
        return 'No completed answer to save.'
    if not state.get('is_approved'):
        return 'The last answer did not pass review, so it was not saved.'
    sources = list(state.get('research_sources', []))
    sources.extend({'title': chunk.get('source', ''), 'url': '', 'chunk': chunk.get('chunk')}
                   for chunk in state.get('document_chunks', [])[:8])
    report = state['final_output']
    try:
        report_id = save_research_report(thread_id, state['query'], report, sources)
=======
def save_last(thread_id):
    try:
        report_id = save_completed_report(thread_id)
    except ValueError as exc:
        return str(exc)
>>>>>>> master
    except ResearchMCPError as exc:
        return f'Could not confirm the report was saved. {exc}'
    return f'Saved report {report_id}.'


if __name__ == '__main__':
    try:
        parser = argparse.ArgumentParser(description='Local research agent workflow')
        parser.add_argument('query', nargs='?')
        parser.add_argument('--document', action='append', default=[], help='Document source; repeat up to five times')
        parser.add_argument('--trace-handoffs', action='store_true', help='Show longer agent output previews')
        args = parser.parse_args()
<<<<<<< HEAD
        imported = migrate_legacy()
        if imported:
            print(f'[DB] Imported {imported} legacy notes; original JSONL retained.')
=======
        # imported = migrate_legacy()
        # if imported:
        #     print(f'[DB] Imported {imported} legacy notes; original JSONL retained.')
>>>>>>> master
        thread_id = active_thread()
        print(f'[SESSION] {thread_id}  Commands: /save, /report <id>, /history, /new, /exit')
        print('[MCP] Available read-only tools:', ', '.join(discover_mcp_tools()) or 'none')
        resumed = resume_pending(thread_id, args.trace_handoffs)
        if resumed is not None:
            print('\nFINAL OUTPUT\n', resumed)
        pending_query = args.query
        while True:
            query = (pending_query if pending_query is not None else input('\nYou> ')).strip()
            pending_query = None
            if not query:
                continue
            if query.lower() in ('/exit', '/quit'):
                break
            if query.lower() == '/new':
                thread_id = new_thread()
                print('[SESSION] New conversation:', thread_id)
                continue
            if query.lower() == '/history':
                for turn in conversation_history(thread_id):
                    print(f"You: {turn['query']}\nAssistant: {turn['answer'][:500]}\n")
                continue
            if query.lower() == '/save' or query.lower() in ('save that research', 'save this research'):
                print('[DB]', save_last(thread_id))
                continue
            if query.split(maxsplit=1)[0].lower() == '/report':
                parts = query.split(maxsplit=1)
                print('\nSAVED REPORT\n', open_saved_report(parts[1] if len(parts) > 1 else ''))
                continue
            print('\nFINAL OUTPUT\n', run(query, args.document, thread_id=thread_id,
                                         trace_handoffs=args.trace_handoffs))
    except (KeyboardInterrupt, EOFError):
        print('\nCancelled. Pending tools were not approved; earlier completed actions remain.')
