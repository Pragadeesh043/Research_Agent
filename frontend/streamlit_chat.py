"""Streamlit chat interface for the local LangGraph research workflow."""
import json
from base64 import b64encode
from urllib.parse import quote
import re
from pathlib import Path
from time import time

import streamlit as st

from .workflow_guide import GUIDE
from .api_client import APIError, request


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
    path = f'/chats/{thread_id}'
    verbose = st.session_state.get('trace_handoffs', False)
    try:
        if interruption is None and query.split(maxsplit=1)[0].lower() == '/report':
            parts = query.split(maxsplit=1)
            request('POST', path + '/reports/open', json={'report_id': parts[1] if len(parts) > 1 else ''})
        else:
            with st.status('Agents working…', expanded=True) as status:
                if interruption is not None:
                    interrupt_id = quote(interruption['interrupt_id'], safe='')
                    result = request('POST', path + f'/approvals/{interrupt_id}',
                                     json={**decision, 'verbose': verbose})
                else:
                    draft = document_draft(thread_id)
                    additions = {name: b64encode(data).decode('ascii') for name, data in draft['added'].items()}
                    result = request('POST', path + '/turns',
                                     json={'query': query, 'additions': additions,
                                           'removals': sorted(draft['removed']), 'verbose': verbose})
                    drafts().pop(thread_id, None)
                for event in result['activity']:
                    status.write(event)
                label = 'Waiting for tool approval' if result['approval'] else 'Answer ready'
                status.update(label=label, state='complete', expanded=False)
    except APIError as exc:
        if exc.status == 409 and interruption is not None:
            st.rerun()
        st.error(str(exc))
        return
    st.rerun()


@st.fragment(run_every=1)
def approval_panel(thread_id, interruption):
    if st.session_state.get('thread_id') != thread_id:
        return
    pending = interruption
    deadline = pending.get('deadline')

    def resume(decision):
        drive(thread_id, '', interruption=interruption, decision=decision)

    remaining = max(0, int((deadline or 0) - time() + 0.999))
    if not remaining:
        resume({'action': 'reject'})
        return
    st.warning(f"Tool approval required: {pending.get('name', 'tool')} · {remaining}s left")
    st.json(pending.get('args', {}))
    with st.form(f"tool_approval_{thread_id}_{pending['interrupt_id']}"):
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


def render_sidebar(thread_id: str, chats: list[dict], state: dict, models: dict) -> None:
    with st.sidebar:
        st.subheader('Chats')
        if st.button('New Chat', use_container_width=True):
            try:
                select_chat(request('POST', '/chats')['chat_id'])
            except APIError as exc:
                st.error(str(exc))
            else:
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
            st.caption(f"Planning and review: {models['planner']}")
            st.caption(f"Writing: {models['writer']}" +
                       (f" · fallback: {models['fallback']}" if models['fallback'] else ''))
            if st.button('Save last approved research', key=f'save_{thread_id}'):
                try:
                    saved = request('POST', f'/chats/{thread_id}/reports')
                    st.info(f"Saved report {saved['report_id']}.")
                except APIError as exc:
                    st.error(str(exc))
            if st.button('Reset context', key=f'reset_{thread_id}'):
                st.session_state.confirm_context_reset = thread_id
            if st.session_state.get('confirm_context_reset') == thread_id:
                if state['approval']:
                    st.warning('Reset memory, clear documents, and abandon the pending turn?')
                else:
                    st.warning('Reset memory and clear documents while keeping the transcript?')
                confirm, cancel = st.columns(2)
                if cancel.button('Cancel', key=f'cancel_reset_{thread_id}'):
                    st.session_state.pop('confirm_context_reset', None)
                    st.rerun()
                if confirm.button('Confirm reset', key=f'confirm_reset_{thread_id}'):
                    try:
                        request('POST', f'/chats/{thread_id}/context/reset')
                    except APIError as exc:
                        st.error(str(exc))
                    else:
                        drafts().pop(thread_id, None)
                        st.session_state.pop('confirm_context_reset', None)
                        st.rerun()
            context_usage(state)
        with st.expander('Workflow Guide'):
            st.markdown(GUIDE)


def drafts() -> dict:
    return st.session_state.setdefault('document_drafts', {})


def document_draft(thread_id: str) -> dict:
    return drafts().setdefault(thread_id, {'added': {}, 'removed': set(), 'error': None, 'generation': 0})


def stage_documents(thread_id: str, widget_key: str, attached: list[str]) -> None:
    draft = document_draft(thread_id)
    files = {Path(file.name).name: file.getvalue() for file in st.session_state[widget_key] or []}
    names = ((set(attached) | draft['added'].keys()) - draft['removed']) | files.keys()
    if len(names) > 5:
        draft['error'] = 'This chat can have at most five documents. Remove a file to add another.'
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


def render_documents(thread_id: str, attached: list[str], *, locked: bool) -> None:
    draft = document_draft(thread_id)
    documents = attached if locked else [name for name in dict.fromkeys([*attached, *draft['added']])
                                         if name not in draft['removed']]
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
                     on_change=stage_documents, args=(thread_id, widget_key, attached))
    if draft['error']:
        st.error(draft['error'])



def run() -> None:
    st.set_page_config(page_title='Research Agents', page_icon='🔎', layout='wide')
    try:
        chats = request('GET', '/chats')
        if not chats:
            request('POST', '/chats')
            chats = request('GET', '/chats')
        chat_ids = {chat['id'] for chat in chats}
        thread_id = st.query_params.get('chat', st.session_state.get('thread_id'))
        if thread_id not in chat_ids:
            thread_id = chats[0]['id']
        state = request('GET', f'/chats/{thread_id}')
        models = request('GET', '/models')
    except APIError as exc:
        st.error(str(exc))
        st.stop()

    if st.session_state.get('thread_id') != thread_id or st.query_params.get('chat') != thread_id:
        select_chat(thread_id)

    render_sidebar(thread_id, chats, state, models)
    title = next(chat['title'] for chat in chats if chat['id'] == thread_id)
    st.title('Research Agents')
    st.text(title if len(title) <= 100 else title[:99] + '…')

    for turn in state['transcript']:
        with st.chat_message('user'):
            st.markdown(turn['query'])
        with st.chat_message('assistant'):
            st.markdown(turn['answer'])
            if turn.get('activity'):
                with st.expander('Workflow activity'):
                    for entry in turn['activity']:
                        st.text(entry)

    if state['approval']:
        with st.chat_message('user'):
            st.markdown(state['pending_query'])
        approval_panel(thread_id, state['approval'])

    with (st.bottom if hasattr(st, 'bottom') else st.container()):
        render_documents(thread_id, state['documents'], locked=bool(state['approval']))
        if not state['approval']:
            query = st.chat_input('Ask a question about a topic or uploaded document', key=f'prompt_{thread_id}')
            if query and query.strip():
                try:
                    drive(thread_id, query.strip())
                except Exception as exc:
                    st.error(f'Workflow failed: {exc}')
