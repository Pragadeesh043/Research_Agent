from langgraph.graph import StateGraph, START, END
from state import ResearchState
from langchain_core.runnables import RunnableConfig
import inspect

def traced(name, fn):
    def node(state: ResearchState, config: RunnableConfig):
        print(f"[GRAPH] Running {name}", flush=True)
        return fn(state, config) if "config" in inspect.signature(fn).parameters else fn(state)
    return node

from models.ollama_models import reasoning_model

from agents.planner_agent import planner_agent
from agents.researcher_agent import researcher_agent, approval_node, execute_tools, route_research
import sqlite3
from pathlib import Path
from langgraph.checkpoint.sqlite import SqliteSaver
from agents.writer_agent import writer_agent
from agents.reviewer_agent import create_reviewer_node
from agents.polisher_agent import polisher_agent
from agents.supervisor_agent import supervisor_agent, route_supervisor
from agents.parallel_research import approve_research_plan, dispatch_research, parallel_search, merge_research

MAX_REVISIONS = 3
reviewer_node = create_reviewer_node(reasoning_model)


def route_after_review(state: ResearchState) -> str:
    if state.get("is_approved", False):
        return "polisher"
    if state.get("revision_count", 0) >= MAX_REVISIONS:
        return "polisher"
    if (state.get('document_chunks') or state.get('is_simple') or state.get('web_approval') is False
            or not state.get('revision_needs_research', True)):
        return 'writer'
    return "researcher"


def reset_research_budget(state: ResearchState) -> dict:
    return {"tool_rounds": 0}


def route_after_planner(state: ResearchState) -> str:
    if (state.get('documents_attached') or state.get('document_chunks')) and not state.get('document_notes'):
        return 'no_evidence'
    if state.get('document_chunks') or state.get('is_simple', False):
        return 'writer'
    return 'approve_research_plan' if len(state.get('research_tasks', [])) >= 2 else 'researcher'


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
builder.add_node("reset_research_budget", traced("reset_research_budget", reset_research_budget))
builder.add_node("supervisor", traced("supervisor", supervisor_agent))
builder.add_node('approve_research_plan', traced('approve_research_plan', approve_research_plan))
builder.add_node('parallel_search', traced('parallel_search', parallel_search))
builder.add_node('merge_research', traced('merge_research', merge_research))
builder.add_node('no_evidence', traced('no_evidence', no_evidence))


builder.add_edge(START, "planner")
builder.add_conditional_edges("planner", route_after_planner, {"writer": "writer", "researcher": "researcher", "approve_research_plan": "approve_research_plan", "no_evidence": "no_evidence"})
builder.add_conditional_edges('approve_research_plan', dispatch_research, ['parallel_search', 'researcher', 'no_evidence'])
builder.add_edge('parallel_search', 'merge_research')
builder.add_edge('merge_research', 'researcher')
builder.add_node("approval", traced("approval", approval_node))
builder.add_node("execute_tools", traced("execute_tools", execute_tools))
builder.add_conditional_edges("researcher", route_research, {"approval": "approval", "writer": "supervisor"})
builder.add_conditional_edges("supervisor", route_supervisor, {"approval": "approval", "writer": "writer", "no_evidence": "no_evidence"})
builder.add_edge("approval", "execute_tools")
builder.add_edge("execute_tools", "researcher")
builder.add_edge("writer", "reviewer")


builder.add_conditional_edges(
    "reviewer",
    route_after_review,
    {
        "researcher": "reset_research_budget",
        "writer": "writer",
        "polisher": "polisher",
    },
)

builder.add_edge("polisher", END)
builder.add_edge('no_evidence', END)
builder.add_edge("reset_research_budget", "researcher")

_checkpoint_connection = sqlite3.connect(
    Path(__file__).resolve().parent / 'research.sqlite3', check_same_thread=False)
graph = builder.compile(checkpointer=SqliteSaver(_checkpoint_connection))

