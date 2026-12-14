<<<<<<< HEAD
from models.ollama_models import reasoning_model
=======
from models.ollama_models import reviewer_model
>>>>>>> master
from agents.planner_agent import planner_agent
from agents.researcher_agent import researcher_agent, approval_node, execute_tools, route_research
import sqlite3
from pathlib import Path
from langgraph.checkpoint.sqlite import SqliteSaver
from agents.writer_agent import writer_agent
from agents.reviewer_agent import create_reviewer_node
from agents.polisher_agent import polisher_agent
from agents.supervisor_agent import (
    supervisor_agent, route_supervisor, delegate_initial_tasks, route_initial_tasks,
    delegate_revision_search, dispatch_research,)
from agents.parallel_research import approve_research_plan, parallel_search, merge_research
from langgraph.graph import StateGraph, START, END
from state import ResearchState
from langchain_core.runnables import RunnableConfig
import inspect
from utils.workflow_runtime import MODEL_CALLS, handoff, prepare_approval

def traced(name, fn):
    def node(state: ResearchState, config: RunnableConfig):
        print(f"[GRAPH] Running {name}", flush=True)
        calls = []
        token = MODEL_CALLS.set(calls)
        try:
            update = fn(state, config) if "config" in inspect.signature(fn).parameters else fn(state)
        finally:
            MODEL_CALLS.reset(token)
        context = handoff(update, 380)
        if context:
            update['supervisor_context'] = [{'node': name, 'handoff': context}]
        if calls:
            update['model_usage'] = [{'agent': name, **call} for call in calls]
        return update
    return node


MAX_REVISIONS = 6
<<<<<<< HEAD
reviewer_node = create_reviewer_node(reasoning_model)
=======
reviewer_node = create_reviewer_node(reviewer_model)
>>>>>>> master


def route_after_review(state: ResearchState) -> str:
    if state.get("is_approved", False):
        return "polisher"
    if state.get("revision_count", 0) >= MAX_REVISIONS:
        return "polisher"
    if (state.get('document_chunks') or state.get('is_simple') or state.get('web_approval') is False
            or not state.get('revision_needs_research', True)):
        return 'writer'
    if len(state.get('followup_queries', [])) >= 2:
        return 'writer'
    return "supervisor_followup"


def supervisor_handoff(state: ResearchState) -> dict:
    if route_research(state) == 'approval':
        calls = state['messages'][-1].tool_calls
        names = ', '.join(dict.fromkeys(call['name'] for call in calls))
        return {'delegation': f'Route proposed tools through approval: {names}'}
    return supervisor_agent(state)


def route_after_planner(state: ResearchState) -> str:
    return route_initial_tasks(state)


def route_supervisor_handoff(state: ResearchState) -> str:
    if route_research(state) == 'approval':
        return 'approval'
    return route_supervisor(state)


def route_after_tool_execution(state: ResearchState) -> str:
    return 'writer' if state.get('supervisor_revision_search') or state.get('approval_status') == 'expired' else 'researcher'


def route_followup(state: ResearchState) -> str:
    return 'prepare_tool_approval' if state.get('supervisor_revision_search') else 'writer'


def no_evidence(state: ResearchState) -> dict:
    if state.get('documents_attached') or state.get('document_chunks'):
        return {'is_approved': False, 'final_output': 'I could not find passages in the uploaded documents that answer this question.'}
    if state.get('web_approval') is False:
        reason = 'Web access was declined and no relevant saved or uploaded evidence was available.'
    elif state.get('web_search_failed'):
        reason = 'The web search failed and supplied no usable evidence.'
    else:
        reason = 'No usable evidence was found for this research request.'
    return {'is_approved': False, 'final_output': (
        f"I can't verify an answer to this question. {reason} "
        'You can provide a document or allow a web search to continue.'
    )}


builder = StateGraph(ResearchState)

builder.add_node("planner", traced("planner", planner_agent))
builder.add_node("researcher", traced("researcher", researcher_agent))
builder.add_node("writer", traced("writer", writer_agent))
builder.add_node("reviewer", traced("reviewer", reviewer_node))
builder.add_node("polisher", traced("polisher", polisher_agent))
builder.add_node("reset_research_budget", traced("supervisor revision delegation", delegate_revision_search))
builder.add_node("supervisor_followup", traced("supervisor_followup", delegate_revision_search))
builder.add_node("supervisor_dispatch", traced("supervisor_dispatch", delegate_initial_tasks))
builder.add_node("supervisor", traced("supervisor", supervisor_handoff))
builder.add_node('approve_research_plan', traced('approve_research_plan', approve_research_plan))
builder.add_node('parallel_search', traced('parallel_search', parallel_search))
builder.add_node('merge_research', traced('merge_research', merge_research))
builder.add_node('no_evidence', traced('no_evidence', no_evidence))


builder.add_edge(START, "planner")
builder.add_edge("planner", "supervisor_dispatch")
builder.add_node('prepare_batch_approval', prepare_approval)
builder.add_node('prepare_tool_approval', prepare_approval)
builder.add_conditional_edges("supervisor_dispatch", route_after_planner, {
    'writer': 'writer', 'researcher': 'researcher', 'no_evidence': 'no_evidence',
    'approve_research_plan': 'prepare_batch_approval',
})
builder.add_edge('prepare_batch_approval', 'approve_research_plan')
builder.add_edge('prepare_tool_approval', 'approval')
builder.add_conditional_edges('approve_research_plan', dispatch_research, ['parallel_search', 'researcher', 'writer', 'no_evidence'])
builder.add_edge('parallel_search', 'merge_research')
builder.add_edge('merge_research', 'researcher')
builder.add_node("approval", traced("approval", approval_node))
builder.add_node("execute_tools", traced("execute_tools", execute_tools))

builder.add_edge("researcher", "supervisor")

builder.add_conditional_edges("supervisor", route_supervisor_handoff, {
    'approval': 'prepare_tool_approval', 'writer': 'writer', 'no_evidence': 'no_evidence',
})
builder.add_edge("approval", "execute_tools")

builder.add_conditional_edges("execute_tools", route_after_tool_execution, ["writer", "researcher"])
builder.add_edge("writer", "reviewer")

builder.add_conditional_edges(
    "reviewer",
    route_after_review,
    {
        "supervisor_followup": "supervisor_followup",
        "writer": "writer",
        "polisher": "polisher",
    },
)

builder.add_edge("polisher", END)
builder.add_edge('no_evidence', END)

builder.add_conditional_edges("reset_research_budget", route_followup, ['prepare_tool_approval', 'writer'])
builder.add_conditional_edges("supervisor_followup", route_followup, ['prepare_tool_approval', 'writer'])

_checkpoint_connection = sqlite3.connect(
    Path(__file__).resolve().parent / 'research.sqlite3', check_same_thread=False)
graph = builder.compile(checkpointer=SqliteSaver(_checkpoint_connection))

