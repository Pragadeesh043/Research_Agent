"""Construct turn state, reset context, and save completed reports."""
from langchain_core.messages import RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.types import Overwrite

from graph import graph
from tools.document_loader import load_documents, load_uploaded_documents
from tools.research_db import active_thread, conversation_history, reset_context_boundary
from tools.research_mcp import save_research_report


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
    graph.update_state({'configurable': {'thread_id': thread_id}}, cleared, as_node='no_evidence')
    reset_context_boundary(thread_id)


def save_completed_report(thread_id: str) -> str:
    snapshot = graph.get_state({'configurable': {'thread_id': thread_id}})
    state = snapshot.values or {}
    if snapshot.next or snapshot.interrupts or not state.get('final_output'):
        raise ValueError('No completed answer to save.')
    if not state.get('is_approved'):
        raise ValueError('The last answer did not pass review.')
    sources = list(state.get('research_sources', []))
    sources.extend({'title': chunk.get('source', ''), 'url': '', 'chunk': chunk.get('chunk')}
                   for chunk in state.get('document_chunks', [])[:8])
    report = state['final_output']
    return save_research_report(thread_id, state['query'], report, sources)
