"""Streamlit chat interface for the local LangGraph research workflow."""
import json
from pathlib import Path
from time import monotonic

import streamlit as st
from langgraph.types import Command

from graph import graph
from workflow_guide import GUIDE
from agents.researcher_agent import TOOLS
from main import make_payload, save_last
from tools.research_db import (
    active_thread, conversation_history, migrate_legacy, new_thread, record_turn,
)
from tools.document_loader import MAX_DOCUMENT_BYTES
from models.ollama_models import reasoning_model, writing_model


st.set_page_config(page_title='Research Agents', page_icon='🔎', layout='wide')


def config(thread_id: str) -> dict:
    return {'configurable': {'thread_id': thread_id}, 'recursion_limit': 60}


def snapshot() -> object:
    return graph.get_state(config(st.session_state.thread_id))


def context_estimate() -> tuple[int, int]:
    """Rough input size estimate; Ollama's actual token count may differ."""
    history = conversation_history(st.session_state.thread_id, 6)
    values = snapshot().values or {}
    text = '\n'.join(str(turn['query']) + str(turn['answer']) for turn in history)
    text += str(values.get('research_notes', '')) + str(values.get('draft', ''))
    text += str(values.get('document_notes', ''))
    return len(text) // 4, 16384


def drive(payload, query: str) -> None:
    """Advance until END or a human approval interrupt, showing node updates."""
    if isinstance(payload, dict):
        st.session_state.trace = []
    trace = st.session_state.setdefault('trace', [])
    started = monotonic()
    with st.status('Agents working…', expanded=True) as status:
        for event in graph.stream(payload, config=config(st.session_state.thread_id),
                                  stream_mode='updates'):
            for node, update in event.items():
                if node == '__interrupt__':
                    trace.append('Paused for tool approval')
                    continue
                detail = f'{node} · {monotonic() - started:.1f}s since start or resume'
                if isinstance(update, dict) and 'research_sources' in update:
                    detail += f" · {len(update['research_sources'])} source records"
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


if 'thread_id' not in st.session_state:
    migrate_legacy()
    st.session_state.thread_id = active_thread()

st.title('Research Agents')
st.caption('Local Ollama · LangGraph · SQLite research memory')

with st.sidebar:
    st.subheader('Conversation')
    st.caption(f"Planning and review: {reasoning_model.primary.model}")
    st.caption(f"Writing: {writing_model.primary.model}" +
               (f" · fallback: {writing_model.fallback.model}" if writing_model.fallback else ''))
    st.code(st.session_state.thread_id, language=None)
    if st.button('New conversation', use_container_width=True):
        st.session_state.thread_id = new_thread()
        st.session_state.trace = []
        st.rerun()
    if st.button('Save last approved research', use_container_width=True):
        st.info(save_last(st.session_state.thread_id))
    uploaded = st.file_uploader('Document sources (.txt, .md)', type=['txt', 'md'],
                                accept_multiple_files=True, help='Up to five files, 10 MB each.')
    estimated, capacity = context_estimate()
    st.subheader('Context estimate')
    st.progress(min(estimated / capacity, 1.0))
    st.caption(f'About {estimated:,} / {capacity:,} tokens in recent state. Approximation only.')
    with st.expander('What the agents can access'):
        st.write('Saved SQLite research, user-provided documents, and read-only files in research_files/.')
        st.write('Web searches pause for approval. Research is saved only when requested.')

chat_tab, guide_tab = st.tabs(["Chat", "Workflow Guide"])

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
        pending = state.interrupts[0].value
        st.warning(f"Tool approval required: {pending.get('name', 'tool')}")
        st.json(pending.get('args', {}))
        with st.form('tool_approval'):
            action = st.radio('Decision', ['Approve', 'Edit', 'Reject'], horizontal=True)
            proposed = st.text_area('Tool arguments as JSON (for Edit)',
                                    value=json.dumps(pending.get('args', {}), indent=2))
            feedback = st.text_input('Rejection feedback (optional)')
            submitted = st.form_submit_button('Continue workflow')
        if submitted:
            decision = {'action': action.lower()}
            if action == 'Edit':
                try:
                    decision['args'] = json.loads(proposed)
                    if not isinstance(decision['args'], dict):
                        raise ValueError('Expected a JSON object')
                    if pending.get('name') == 'parallel_web_research':
                        queries = decision['args'].get('queries')
                        if not isinstance(queries, list) or not 1 <= len(queries) <= 3 or not all(isinstance(q, str) and q.strip() for q in queries):
                            raise ValueError('Provide 1–3 nonempty search queries')
                    elif pending.get('name') in TOOLS:
                        TOOLS[pending['name']].args_schema.model_validate(decision['args'])
                    else:
                        raise ValueError('Unknown tool request')
                except (ValueError, json.JSONDecodeError) as exc:
                    st.error(f'Invalid arguments: {exc}')
                    st.stop()
            if action == 'Reject':
                decision['feedback'] = feedback
            try:
                st.session_state.setdefault('trace', []).append(f"Tool decision: {action}")
                drive(Command(resume=decision), state.values.get('query', ''))
            except Exception as exc:
                st.error(f'Workflow failed: {exc}')
    else:
        query = st.chat_input('Ask a question about a topic or uploaded document')
        if query:
            try:
                if len(uploaded or []) > 5:
                    raise ValueError('Upload at most five documents')
                files = [(Path(file.name).name, file.getvalue()) for file in (uploaded or [])]
                if any(len(content) > MAX_DOCUMENT_BYTES for _, content in files):
                    raise ValueError('Each uploaded document must be 10 MB or smaller')
                drive(make_payload(query, uploaded_documents=files,
                                   thread_id=st.session_state.thread_id), query)
            except Exception as exc:
                st.error(f'Workflow failed: {exc}')
