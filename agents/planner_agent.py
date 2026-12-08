
from langchain_core.runnables import RunnableConfig
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.exceptions import OutputParserException
import re

from state import ResearchState
from models.ollama_models import reasoning_model
from prompts.planner_prompt import PLANNER_PROMPT
from schemas.planner_schema import PlannerOutput
from tools.protocol_scope import wants_mcp_overview, MCP_SCOPE
from tools.research_coverage import report_objectives
from agents.supervisor_agent import needs_current_evidence, is_brief_general_explanation, SOURCE_REQUEST

EXPLICIT_LOOKUP = re.compile(r'\b(?:search|look up|web|official docs|references)\b', re.I)


def is_stable_database_comparison(query: str) -> bool:
    """Recognize a common conceptual comparison even if the model over-plans it."""
    return bool(
        re.search(r'\bpostgres(?:\s*sql)?\b', query, re.I)
        and re.search(r'\bsql\s*lite\b', query, re.I)
        and re.search(r'\b(?:compar\w*|differ\w*|versus|vs)\b', query, re.I)
        and not re.search(r'\b(?:versions?|releases?|benchmarks?|security|history|over the years)\b|\b\d+(?:\.\d+)*\b', query, re.I)
        and not needs_current_evidence(query)
        and not SOURCE_REQUEST.search(query)
        and not EXPLICIT_LOOKUP.search(query)
    )


def planner_agent(
    state: ResearchState,
    config: RunnableConfig
):
    if state.get('documents_attached') or state.get('document_chunks'):
        return {
            'plan': 'Answer from the uploaded document evidence and identify any gaps.',
            'research_notes': '', 'saved_reports': [], 'is_simple': False, 'research_tasks': [],
        }
    if is_stable_database_comparison(state['query']):
        return {
            'plan': 'Explain both databases and compare their architecture, SQL behavior, '
                    'concurrency, operations, and typical uses at the requested depth.',
            'research_notes': '', 'saved_reports': [], 'is_simple': True, 'research_tasks': [],
        }

    messages = [
        SystemMessage(content=PLANNER_PROMPT),
        HumanMessage(content=(
            "Recent conversation (use only to resolve follow-up references):\n"
            + str(state.get('chat_history', [])[-4:])[:1800]
            + "\n\nCurrent user question:\n" + state["query"]
            + "\n\nAttached documents:\n" + state.get('document_notes', '')[:3000]
        ))
    ]

    try:
        output = reasoning_model.with_structured_output(PlannerOutput).invoke(messages, config=config)
    except OutputParserException:
        output = None
    if output is None:
        output = PlannerOutput(plan='Identify the evidence required and answer the question.', is_simple=False, research_tasks=[])

    query = state['query']
    previous = state.get('chat_history', [])[-1:]
    conceptual_followup = bool(
        previous and is_brief_general_explanation(previous[0]['query'])
        and re.search(r'^\s*(why|how)\b.*\b(that|it|those|they)\b', query, re.I)
    )
    is_simple = (output.is_simple or is_brief_general_explanation(query) or conceptual_followup
                 ) and not needs_current_evidence(query) and not SOURCE_REQUEST.search(query) and not EXPLICIT_LOOKUP.search(query)
    research_tasks = [task.strip() for task in output.research_tasks[:3] if task.strip()]
    if not is_simple:
        research_tasks = report_objectives(query, research_tasks)
        if len(research_tasks) > 1 and all(' ' not in task for task in research_tasks):
            research_tasks = [f'{task} architecture concepts workflow official documentation'
                              for task in research_tasks]
    if wants_mcp_overview(query) and not is_simple:
        research_tasks = [
            'Model Context Protocol specification overview architecture hosts clients servers',
            'Model Context Protocol specification tools resources prompts server capabilities',
            'Model Context Protocol specification connection lifecycle and security boundaries',
        ]
    if not state.get('document_chunks'):
        research_tasks = [task for task in research_tasks
                          if not any(term in task.casefold() for term in ('attached document', 'uploaded document', 'provided document'))]
    return {
        "plan": f"Original subject and constraints: {state['query']}\nExecution plan: "
                + (MCP_SCOPE if wants_mcp_overview(query) else output.plan),
        "is_simple": is_simple,
        "research_tasks": research_tasks if not state.get('document_chunks') and not is_simple else [],
    }

# def planner_agent(state):

#     log(
#         "Planner",
#         f"Query: {state['query']}"
#         )
#     log(
#         "Planner",
#         "Started planning"
#     )

#     response = reasoning_model.invoke(...)

#     log(
#         "Planner",
#         "Plan generated"
#     )

#     return {
#         "plan": response.content
#     }
# class PlannerOutput(BaseModel):
#     plan: str
#     is_simple: bool


# def planner_agent(
#     state: ResearchState, config: RunnableConfig
# ):

#     messages = [
#         SystemMessage(
#             content="""
# You are a planning agent.

# Return only:

# {
#   "plan": "...",
#   "is_simple": true
# }
# """
#         ),
#         HumanMessage(
#             content=state["query"]
#         )
#     ]

#     output = (
#         reasoning_model
#         .with_structured_output(
#             PlannerOutput
#         )
#         .invoke(messages, config=config)
#     )

#     return {
#         "plan": output.plan,
#         "is_simple": output.is_simple
#     }

