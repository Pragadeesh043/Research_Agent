"""Streamlit chat interface for the local LangGraph research workflow."""
import json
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
    active_thread, conversation_history, new_thread, record_turn,
)# migrate_legacy,
from tools.document_loader import MAX_DOCUMENT_BYTES
from tools.research_mcp import open_saved_report
from models.ollama_models import reasoning_model, writing_model


st.set_page_config(page_title='Research Agents', page_icon='🔎', layout='wide')


def config(thread_id: str) -> dict:
    return {'configurable': {'thread_id': thread_id}, 'recursion_limit': 60}


def snapshot() -> object:
    return graph.get_state(config(st.session_state.thread_id))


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


def drive(payload, query: str, *, expected_interrupt=None) -> None:
    lock = thread_locks()[st.session_state.thread_id]
    if not lock.acquire(blocking=False):
        st.info('This conversation is already running.')
        return
    try:
        current = snapshot()
        if expected_interrupt is not None:
            if not current.interrupts or current.interrupts[0].id != expected_interrupt:
                st.rerun()
        elif current.interrupts:
            st.rerun()
        # The lock keeps other UI sessions from resetting while the model call is active.
        _drive(payload, query)
    finally:
        lock.release()


def _drive(payload, query: str) -> None:
    """Advance until END or a human approval interrupt, showing node updates."""
    if isinstance(payload, dict):
        st.session_state.trace = []
    trace = st.session_state.setdefault('trace', [])
    started = monotonic()
    with st.status('Agents working…', expanded=True) as status:
        for mode, event in graph.stream(payload, config=config(st.session_state.thread_id),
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
                    status.write(f"Plan: {update.get('plan', '')[:500]}")
        state = snapshot()
        if state.interrupts:
            status.update(label='Waiting for tool approval', state='running', expanded=False)
        elif state.next:
            status.update(label='Workflow paused unexpectedly', state='error')
        else:
            answer = state.values.get('final_output', '')
            record_turn(st.session_state.thread_id, query, answer, trace)
            status.update(label='Answer ready', state='complete', expanded=False)
    st.rerun()


# if 'thread_id' not in st.session_state:
#     migrate_legacy()
st.session_state.thread_id = active_thread()

st.title('Research Agents')
st.caption('Local Ollama · LangGraph · SQLite research memory')

with st.sidebar:
    st.subheader('Conversation')
    st.checkbox('Detailed terminal handoff logs', key='trace_handoffs',
                help='Print longer agent output previews in the terminal running Streamlit.')
    st.caption(f"Planning and review: {reasoning_model.primary.model}")
    st.caption(f"Writing: {writing_model.primary.model}" +
               (f" · fallback: {writing_model.fallback.model}" if writing_model.fallback else ''))
    st.code(st.session_state.thread_id, language=None)
    if st.button('New conversation', use_container_width=True):
        st.session_state.thread_id = new_thread()
        st.session_state.trace = []
        st.session_state.confirm_context_reset = False
        st.rerun()
    if st.button('Save last approved research', use_container_width=True):
        st.info(save_last(st.session_state.thread_id))
    uploaded = st.file_uploader('Document sources (.txt, .md)', type=['txt', 'md'],
                                accept_multiple_files=True, help='Up to five files, 10 MB each.',
                                key=f"uploads_{st.session_state.thread_id}_{st.session_state.get('upload_generation', 0)}")
    lock = thread_locks()[st.session_state.thread_id]
    if st.button('Reset context', disabled=lock.locked(), use_container_width=True):
        st.session_state.confirm_context_reset = True
    if st.session_state.get('confirm_context_reset'):
        pending_reset = bool(snapshot().interrupts)
        st.warning('Reset context and abandon the pending turn?' if pending_reset
                   else 'Reset model context and keep visible chat history?')
        confirm, cancel = st.columns(2)
        if cancel.button('Cancel reset'):
            st.session_state.confirm_context_reset = False
            st.rerun()
        if confirm.button('Confirm reset', disabled=lock.locked()) and lock.acquire(blocking=False):
            try:
                reset_context(st.session_state.thread_id)
                st.session_state.trace = []
                st.session_state.confirm_context_reset = False
                st.session_state.upload_generation = st.session_state.get('upload_generation', 0) + 1
            finally:
                lock.release()
            st.rerun()
    context_usage(snapshot().values or {})
    with st.expander('What the agents can access'):
        st.write('Saved SQLite research through MCP, plus user-provided documents.')
        st.write('Web searches pause for approval. Research is saved only when requested.')

chat_tab, guide_tab = st.tabs(["Chat", "Workflow Guide"])


@st.fragment(run_every=1)
def approval_panel(interruption, query):
    pending = interruption.value
    deadline = pending.get('deadline')

    def resume(decision):
        decision = approval_decision(pending, decision)
        st.session_state.setdefault('trace', []).append(f"Tool decision: {decision['action'].capitalize()}")
        drive(Command(resume=decision), query, expected_interrupt=interruption.id)

    remaining = max(0, int((deadline or 0) - time() + 0.999))
    if not remaining:
        resume({'action': 'expired'})
        return
    st.warning(f"Tool approval required: {pending.get('name', 'tool')} · {remaining}s left")
    st.json(pending.get('args', {}))
    with st.form(f'tool_approval_{interruption.id}'):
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

with guide_tab:
    st.markdown(GUIDE)

with chat_tab:
    for turn in conversation_history(st.session_state.thread_id, 50):
        with st.chat_message('user'):
            st.markdown(turn['query'])
        with st.chat_message('assistant'):
            st.markdown(turn['answer'])
            if turn.get('trace'):
                with st.expander('Workflow activity'):
                    for entry in turn['trace']:
                        st.text(entry)

    state = snapshot()
    if state.interrupts:
        approval_panel(state.interrupts[0], state.values.get('query', ''))
    else:
        query = st.chat_input('Ask a question about a topic or uploaded document')
        if query and query.strip():
            try:
                parts = query.split(maxsplit=1)
                if parts[0].lower() == '/report':
                    answer = open_saved_report(parts[1] if len(parts) > 1 else '')
                    record_turn(st.session_state.thread_id, query, answer, ['Read saved report through MCP'])
                    st.rerun()
                if len(uploaded or []) > 5:
                    raise ValueError('Upload at most five documents')
                files = [(Path(file.name).name, file.getvalue()) for file in (uploaded or [])]
                if any(len(content) > MAX_DOCUMENT_BYTES for _, content in files):
                    raise ValueError('Each uploaded document must be 10 MB or smaller')
                drive(make_payload(query, uploaded_documents=files,
                                   thread_id=st.session_state.thread_id), query)
            except Exception as exc:
                st.error(f'Workflow failed: {exc}')
