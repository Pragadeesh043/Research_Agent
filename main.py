"""Terminal entry point with approval before web research."""
import json
import argparse
from uuid import uuid4
from langgraph.types import Command, Overwrite
from langchain_core.messages import RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from graph import graph
from utils.callbacks import TerminalCallbackHandler, preview
from agents.researcher_agent import TOOLS
from tools.document_loader import load_documents, load_uploaded_documents, select_document_evidence
from tools.research_db import (
    active_thread, new_thread, migrate_legacy, record_turn, conversation_history,
    save_research_db,
)
from tools.filesystem_mcp import discover_mcp_tools


def ask_approval(pending):
    print('\n[APPROVAL REQUIRED]', pending['name'])
    print(json.dumps(pending['args'], indent=2, ensure_ascii=False))
    while True:
        choice = input('[a] Approve  [e] Edit  [r] Reject: ').strip().lower()
        if choice == 'a':
            return {'action': 'approve'}
        if choice == 'r':
            return {'action': 'reject', 'feedback': input('Feedback to researcher: ')}
        if choice == 'e':
            try:
                args = json.loads(input('Enter complete replacement arguments as JSON: '))
                if not isinstance(args, dict):
                    raise ValueError('Expected a JSON object')
                if pending['name'] == 'parallel_web_research':
                    queries = args.get('queries')
                    if not isinstance(queries, list) or not 1 <= len(queries) <= 3 or not all(isinstance(q, str) and q.strip() for q in queries):
                        raise ValueError('Provide 1-3 nonempty query strings in "queries"')
                else:
                    TOOLS[pending['name']].args_schema.model_validate(args)
                return {'action': 'edit', 'args': args}
            except (ValueError, KeyError, TypeError) as exc:
                print('Invalid arguments:', exc)
        else:
            print('Choose a, e or r.')


def _config(thread_id):
    return {'configurable': {'thread_id': thread_id},
            'callbacks': [TerminalCallbackHandler()], 'recursion_limit': 60}


def _resume_or_stream(payload, config):
    while True:
        for event in graph.stream(payload, config=config, stream_mode='updates'):
            for node, update in event.items():
                if node != '__interrupt__':
                    print(f'[GRAPH] Completed {node}: {preview(list(update) if isinstance(update, dict) else update)}')
        snapshot = graph.get_state(config)
        print('[GRAPH] Next:', ', '.join(snapshot.next) or 'END')
        if not snapshot.interrupts:
            if snapshot.next:
                raise RuntimeError('Graph stopped without an approval interrupt')
            return snapshot.values.get('final_output', '')
        payload = Command(resume=ask_approval(snapshot.interrupts[0].value))


def resume_pending(thread_id):
    config = _config(thread_id)
    snapshot = graph.get_state(config)
    if not snapshot.interrupts:
        return None
    print(f'[SESSION] Resuming pending approval for {thread_id}')
    answer = _resume_or_stream(Command(resume=ask_approval(snapshot.interrupts[0].value)), config)
    record_turn(thread_id, snapshot.values.get('query', ''), answer)
    return answer


def run(query, documents=None, uploaded_documents=None, thread_id=None):
    thread_id = thread_id or active_thread()
    config = _config(thread_id)
    if graph.get_state(config).interrupts:
        raise RuntimeError('Resume the pending approval before asking another question')
    payload = make_payload(query, documents, uploaded_documents, thread_id)
    answer = _resume_or_stream(payload, config)
    record_turn(thread_id, query, answer)
    return answer


def make_payload(query, documents=None, uploaded_documents=None, thread_id=None):
    thread_id = thread_id or active_thread()
    chunks = load_documents(documents or []) + load_uploaded_documents(uploaded_documents or [])
    payload = {'query': query, 'document_chunks': chunks,
               'documents_attached': bool(documents or uploaded_documents),
               'document_notes': select_document_evidence(query, chunks),
               'plan': '', 'is_simple': False, 'research_notes': '', 'draft': '',
               'is_approved': False, 'review_feedback': '', 'revision_count': 0,
               'final_output': '', 'tool_rounds': 0, 'approved_calls': [],
               'web_approval': None, 'research_sources': [], 'research_saved': False,
               'revision_started': False, 'supervisor_search_requested': False,
               'revision_needs_research': True,
               'research_tasks': [], 'approved_research_tasks': [],
               'saved_reports': [],
               'draft_sources': [],
               'web_search_failed': False,
               'parallel_results': Overwrite([]),
               'messages': [RemoveMessage(id=REMOVE_ALL_MESSAGES)],
               'chat_history': [{key: turn[key] for key in ('query', 'answer')}
                                for turn in conversation_history(thread_id, 6)]}
    return payload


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
    report_id = save_research_db.invoke({'thread_id': thread_id, 'topic': state['query'],
                                         'report': report, 'sources': sources})
    return f'Saved report {report_id}.'


if __name__ == '__main__':
    try:
        parser = argparse.ArgumentParser(description='Local research agent workflow')
        parser.add_argument('query', nargs='?')
        parser.add_argument('--document', action='append', default=[], help='Document source; repeat up to five times')
        args = parser.parse_args()
        imported = migrate_legacy()
        if imported:
            print(f'[DB] Imported {imported} legacy notes; original JSONL retained.')
        thread_id = active_thread()
        print(f'[SESSION] {thread_id}  Commands: /save, /history, /new, /exit')
        print('[MCP] Available read-only tools:', ', '.join(discover_mcp_tools()) or 'none')
        resumed = resume_pending(thread_id)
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
            print('\nFINAL OUTPUT\n', run(query, args.document, thread_id=thread_id))
    except (KeyboardInterrupt, EOFError):
        print('\nCancelled. Pending tools were not approved; earlier completed actions remain.')
