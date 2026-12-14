<<<<<<< HEAD
"""Streamlit chat interface for the local LangGraph research workflow."""
import json
import re
from collections import defaultdict
from pathlib import Path
from threading import Lock
from time import monotonic, time

import streamlit as st
from langgraph.types import Command

from graph import graph
from workflow_guide import GUIDE
from agents.researcher_agent import TOOLS
from main import make_payload, reset_context, save_last
from utils.workflow_runtime import approval_decision, log_stream_event
from tools.research_db import (
    active_thread, chat_documents, conversation_history, list_chats, new_thread,
    pending_trace, record_turn, save_pending_trace, start_chat_turn,
)
from tools.document_loader import load_uploaded_documents
from tools.research_mcp import open_saved_report
from models.ollama_models import reasoning_model, writing_model


st.set_page_config(page_title='Research Agents', page_icon='🔎', layout='wide')


def config(thread_id: str) -> dict:
    return {'configurable': {'thread_id': thread_id, 'report_thread_id': thread_id},
            'recursion_limit': 60}


def snapshot(thread_id: str):
    return graph.get_state(config(thread_id))


@st.cache_resource
def thread_locks():
    return defaultdict(Lock)


def context_usage(values: dict) -> None:
    st.subheader('Model context usage')
    calls = values.get('model_usage', [])
    if not calls:
        st.caption('Awaiting measurement from Ollama.')
        return

    def display(label, call):
        count_in, count_out = call.get('input'), call.get('output')
        caption = f"{label} · {call['agent']} · {call['model']}"
        if count_in is None or count_out is None:
            st.caption(f'{caption} · Usage unavailable')
            return
        capacity = call.get('capacity')
        if capacity:
            st.progress(min((count_in + count_out) / capacity, 1.0))
        window = f'{capacity:,} configured context' if capacity else 'Context capacity unavailable'
        st.caption(f'{caption} · {count_in:,} input + {count_out:,} output · {window}')

    display('Latest call', calls[-1])
    measured = [c for c in calls if c.get('input') is not None and c.get('output') is not None]
    if measured:
        display('Peak call this turn', max(measured, key=lambda c: c['input'] + c['output']))


def drive(thread_id: str, query: str, *, interruption=None, decision=None) -> None:
    if st.session_state.get('thread_id') != thread_id:
        return
    lock = thread_locks()[thread_id]
    if not lock.acquire(blocking=False):
        st.info('This conversation is already running.')
        return
    try:
        current = snapshot(thread_id)
        if interruption is not None:
            if not current.interrupts or current.interrupts[0].id != interruption.id:
                st.rerun()
            query = current.values.get('query', '')
            trace = pending_trace(thread_id, interruption.id)
            trace.append(f"Tool decision: {decision['action'].capitalize()}")
            payload = Command(resume=decision)
        elif current.interrupts:
            st.rerun()
        else:
            parts = query.split(maxsplit=1)
            if parts[0].lower() == '/report':
                answer = open_saved_report(parts[1] if len(parts) > 1 else '')
                record_turn(thread_id, query, answer, ['Read saved report through MCP'])
                st.rerun()
            documents = effective_documents(thread_id)
            payload = make_payload(query, uploaded_documents=list(documents.items()),
                                   thread_id=thread_id, scope_reports=True)
            start_chat_turn(thread_id, query, documents)
            drafts().pop(thread_id, None)
            trace = []
        _drive(thread_id, payload, query, trace)
    finally:
        lock.release()


def _drive(thread_id: str, payload, query: str, trace: list[str]) -> None:
    """Advance until END or a human approval interrupt, showing node updates."""
    started = monotonic()
    with st.status('Agents working…', expanded=True) as status:
        for mode, event in graph.stream(payload, config=config(thread_id),
                                        stream_mode=['updates', 'checkpoints']):
            log_stream_event(mode, event, verbose=st.session_state.get('trace_handoffs', False))
            if mode != 'updates':
                continue
            for node, update in event.items():
                if node == '__interrupt__':
                    trace.append('Paused for tool approval')
                    continue
                detail = f'{node} · {monotonic() - started:.1f}s since start or resume'
                if isinstance(update, dict) and update.get('delegation'):
                    detail += f" · {update['delegation']}"
                if isinstance(update, dict) and update.get('approval_status') == 'expired':
                    detail += ' · Approval expired'
                if isinstance(update, dict) and 'research_sources' in update:
                    detail += f" · {len(update['research_sources'])} source records"
                if isinstance(update, dict) and 'covered_objectives' in update:
                    covered = len(update['covered_objectives'])
                    total = covered + len(update.get('coverage_gaps', []))
                    detail += f' · {covered}/{total} research objectives drafted'
                if node == 'reviewer' and isinstance(update, dict):
                    verdict = 'approved' if update.get('is_approved') else 'revision requested'
                    detail += f' · {verdict}'
                    feedback = update.get('review_feedback', '').strip()
                    if feedback:
                        detail += '\n' + feedback[:500]
                trace.append(detail)
                status.write(detail)
                if node == 'planner' and isinstance(update, dict):
                    plan = f"Plan: {update.get('plan', '')[:500]}"
                    trace.append(plan)
                    status.write(plan)
        state = snapshot(thread_id)
        if state.interrupts:
            save_pending_trace(thread_id, state.interrupts[0].id, trace)
            status.update(label='Waiting for tool approval', state='running', expanded=False)
        elif state.next:
            status.update(label='Workflow paused unexpectedly', state='error')
        else:
            answer = state.values.get('final_output', '')
            record_turn(thread_id, query, answer, trace)
            status.update(label='Answer ready', state='complete', expanded=False)
    st.rerun()


@st.fragment(run_every=1)
def approval_panel(thread_id, interruption):
    if st.session_state.get('thread_id') != thread_id:
        return
    pending = interruption.value
    deadline = pending.get('deadline')

    def resume(decision):
        decision = approval_decision(pending, decision)
        drive(thread_id, '', interruption=interruption, decision=decision)

    remaining = max(0, int((deadline or 0) - time() + 0.999))
    if not remaining:
        resume({'action': 'expired'})
        return
    st.warning(f"Tool approval required: {pending.get('name', 'tool')} · {remaining}s left")
    st.json(pending.get('args', {}))
    with st.form(f'tool_approval_{thread_id}_{interruption.id}'):
        action = st.radio('Decision', ['Approve', 'Edit', 'Reject'], horizontal=True)
        proposed = st.text_area('Tool arguments as JSON (for Edit)',
                                value=json.dumps(pending.get('args', {}), indent=2))
        feedback = st.text_input('Rejection feedback (optional)')
        submitted = st.form_submit_button('Continue workflow')
    if not submitted:
        return
    decision = {'action': action.lower()}
    if action == 'Edit':
        try:
            args = json.loads(proposed)
            if not isinstance(args, dict):
                raise ValueError('Expected a JSON object')
            if pending['name'] == 'parallel_web_research':
                queries = args.get('queries')
                if not isinstance(queries, list) or not 1 <= len(queries) <= 3 or not all(isinstance(q, str) and q.strip() for q in queries):
                    raise ValueError('Provide 1–3 nonempty search queries')
            else:
                TOOLS[pending['name']].args_schema.model_validate(args)
            decision['args'] = args
        except (ValueError, KeyError) as exc:
            st.error(f'Invalid arguments: {exc}')
            return
    if action == 'Reject':
        decision['feedback'] = feedback
    try:
        resume(decision)
    except Exception as exc:
        st.error(f'Workflow failed: {exc}')


def select_chat(thread_id: str) -> None:
    st.session_state.thread_id = thread_id
    st.query_params['chat'] = thread_id
    st.session_state.pop('confirm_context_reset', None)


def render_sidebar(thread_id: str, chats: list[dict], state) -> None:
    with st.sidebar:
        st.subheader('Chats')
        if st.button('New Chat', use_container_width=True):
            select_chat(new_thread(make_active=False))
            st.rerun()
        search = st.text_input('Search chats').strip().casefold()
        results = [chat for chat in chats if search in chat['title'].casefold()]
        chat_list = st.container(height=280, border=False) if len(results) > 6 else st.container()
        with chat_list:
            for chat in results:
                title = chat['title']
                label = re.sub(r'([\\`*_{}\[\]<>()!~$#:|])', r'\\\1',
                               title if len(title) <= 55 else title[:54] + '…')
                is_selected = chat['id'] == thread_id
                if st.button(label, key=f"chat_{chat['id']}", help=title,
                             type='primary' if is_selected else 'secondary', use_container_width=True):
                    if not is_selected:
                        select_chat(chat['id'])
                        st.rerun()
            if not results:
                st.caption('No matching chats.')

        with st.expander('Research controls'):
            st.checkbox('Detailed terminal handoff logs', key='trace_handoffs')
            st.caption(f"Planning and review: {reasoning_model.primary.model}")
            st.caption(f"Writing: {writing_model.primary.model}" +
                       (f" · fallback: {writing_model.fallback.model}" if writing_model.fallback else ''))
            lock = thread_locks()[thread_id]
            if st.button('Save last approved research', disabled=lock.locked(), key=f'save_{thread_id}'):
                st.info(save_last(thread_id))
            if st.button('Reset context', disabled=lock.locked(), key=f'reset_{thread_id}'):
                st.session_state.confirm_context_reset = thread_id
            if st.session_state.get('confirm_context_reset') == thread_id:
                if state.interrupts:
                    st.warning('Reset memory, clear documents, and abandon the pending turn?')
                else:
                    st.warning('Reset memory and clear documents while keeping the transcript?')
                confirm, cancel = st.columns(2)
                if cancel.button('Cancel', key=f'cancel_reset_{thread_id}'):
                    st.session_state.pop('confirm_context_reset', None)
                    st.rerun()
                if confirm.button('Confirm reset', disabled=lock.locked(), key=f'confirm_reset_{thread_id}'):
                    if lock.acquire(blocking=False):
                        try:
                            reset_context(thread_id)
                            drafts().pop(thread_id, None)
                            st.session_state.pop('confirm_context_reset', None)
                        finally:
                            lock.release()
                        st.rerun()
            context_usage(state.values or {})
        with st.expander('Workflow Guide'):
            st.markdown(GUIDE)


def drafts() -> dict:
    return st.session_state.setdefault('document_drafts', {})


def document_draft(thread_id: str) -> dict:
    return drafts().setdefault(thread_id, {'added': {}, 'removed': set(), 'error': None, 'generation': 0})


def effective_documents(thread_id: str) -> dict[str, bytes]:
    draft = document_draft(thread_id)
    return {name: data for name, data in (chat_documents(thread_id) | draft['added']).items()
            if name not in draft['removed']}


def stage_documents(thread_id: str, widget_key: str) -> None:
    draft = document_draft(thread_id)
    files = {Path(file.name).name: file.getvalue() for file in st.session_state[widget_key] or []}
    try:
        load_uploaded_documents(list(files.items()))
        if len(effective_documents(thread_id) | files) > 5:
            raise ValueError('This chat can have at most five documents. Remove a file to add another.')
    except ValueError as exc:
        draft['error'] = str(exc)
    else:
        draft['added'].update(files)
        draft['removed'].difference_update(files)
        draft['error'] = None
    draft['generation'] += 1


def remove_document(thread_id: str, name: str) -> None:
    draft = document_draft(thread_id)
    draft['added'].pop(name, None)
    draft['removed'].add(name)
    draft['error'] = None


def render_documents(thread_id: str, *, locked: bool) -> None:
    draft = document_draft(thread_id)
    documents = chat_documents(thread_id) if locked else effective_documents(thread_id)
    for name in documents:
        filename, action = st.columns([5, 1])
        staged = not locked and name in draft['added']
        filename.text(f"{name} · {'Ready to attach' if staged else 'Attached'}")
        if not locked:
            action.button('Remove', key=f'remove_{thread_id}_{name}', help=f'Remove {name}',
                          on_click=remove_document, args=(thread_id, name))
    if locked:
        return
    if draft['removed']:
        st.caption('File removals apply when you send your next prompt.')
    widget_key = f"uploads_{thread_id}_{draft['generation']}"
    st.file_uploader('Upload Document', type=['txt', 'md'], accept_multiple_files=True,
                     help='Up to five TXT or Markdown documents, 10 MB each.', key=widget_key,
                     on_change=stage_documents, args=(thread_id, widget_key))
    if draft['error']:
        st.error(draft['error'])


chats = list_chats()
chat_ids = {chat['id'] for chat in chats}
thread_id = st.query_params.get('chat', st.session_state.get('thread_id'))
if thread_id not in chat_ids:
    thread_id = active_thread()
    if thread_id not in chat_ids:
        chats = list_chats()
if st.session_state.get('thread_id') != thread_id or st.query_params.get('chat') != thread_id:
    select_chat(thread_id)

state = snapshot(thread_id)
render_sidebar(thread_id, chats, state)
title = next(chat['title'] for chat in chats if chat['id'] == thread_id)
st.title('Research Agents')
st.text(title if len(title) <= 100 else title[:99] + '…')

for turn in conversation_history(thread_id, None):
    with st.chat_message('user'):
        st.markdown(turn['query'])
    with st.chat_message('assistant'):
        st.markdown(turn['answer'])
        if turn.get('trace'):
            with st.expander('Workflow activity'):
                for entry in turn['trace']:
                    st.text(entry)

if state.interrupts:
    with st.chat_message('user'):
        st.markdown(state.values.get('query', ''))
    approval_panel(thread_id, state.interrupts[0])

with (st.bottom if hasattr(st, 'bottom') else st.container()):
    render_documents(thread_id, locked=bool(state.interrupts))
    if not state.interrupts:
        query = st.chat_input('Ask a question about a topic or uploaded document', key=f'prompt_{thread_id}')
        if query and query.strip():
            try:
                drive(thread_id, query.strip())
            except Exception as exc:
                st.error(f'Workflow failed: {exc}')
=======
"""Streamlit entry point for the research chat."""
from frontend.streamlit_chat import run


if __name__ == "__main__":
    run()
>>>>>>> master
