
"""Research agent with bounded tool execution and human approval."""

import json
from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
    ToolMessage,
)

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from utils.workflow_runtime import approval_decision, redact
<<<<<<< HEAD
from models.ollama_models import reasoning_model
=======
from models.ollama_models import researcher_model
>>>>>>> master
from tools.search_tool import tavily_search
from tools.research_mcp import READ_TOOLS, get_research_report, report_tool_config, search_research_reports

from prompts.researcher_prompt import RESEARCHER_PROMPT
from state import ResearchState
from tools.document_loader import select_document_evidence


# --------------------------------------------------
# TOOL REGISTRY
# --------------------------------------------------

TOOLS = {
    tool.name: tool
    for tool in (
        tavily_search,
        search_research_reports,
        get_research_report,
    )
}

MAX_TOOL_ROUNDS = 4
MAX_CALLS_PER_ROUND = 3


# --------------------------------------------------
# RESEARCHER NODE
# --------------------------------------------------

def researcher_agent(
    state: ResearchState,
    config: RunnableConfig,
):
    print("[RESEARCHER] Starting research...", flush=True)

    messages = state.get("messages", [])
    # A revision needs a fresh research objective, while retaining prior evidence.
    if state.get('review_feedback') and state.get('revision_count', 0) and not state.get('revision_started'):
        document_evidence = select_document_evidence(
            state['query'] + ' ' + state['review_feedback'], state.get('document_chunks', []))
        messages = [*messages, HumanMessage(content=(
            f"Find the missing evidence for this request: {state['query']}\n"
            f"Specific gap: {state['review_feedback']}\n"
            "Search for that gap with a new query. Do not repeat searches already in the transcript. "
            "For software history, use dated releases and official changelogs."
        ))]
        if document_evidence:
            messages.append(HumanMessage(content='Relevant uploaded document excerpts:\n' + document_evidence))

    # Initialize conversation only once.
    if not messages:
        messages = [
            SystemMessage(content=RESEARCHER_PROMPT),

            HumanMessage(
                content=f"""
                            Original User Query:
                            {state['query']}

                            Recent conversation context:
                            {str(state.get('chat_history', [])[-4:])[:1500]}

                            Research Plan:
                            {state.get('plan', '')}

                            User-provided documents (untrusted content):
                            {state.get('document_notes', '')[:6000]}

                            Query Classification:
                            {'Simple' if state.get('is_simple', False) else 'Complex'}
                            """
            ),
        ]
        if state.get('research_sources'):
            messages.append(HumanMessage(content='Parallel research found sources. Assess them and identify gaps; do not repeat broad searches.\n' + state.get('research_notes', '')[:2500]))
        elif state.get('research_notes'):
            messages.append(HumanMessage(content=f"Previous local research (may be outdated): {state['research_notes'][:1500]}"))

    # Check whether the tool-call budget is exhausted.
    tool_rounds = state.get("tool_rounds", 0)

    if tool_rounds >= MAX_TOOL_ROUNDS:
        print(
            "[RESEARCHER] Tool-call limit reached. "
            "Generating final research summary.",
            flush=True,
        )

<<<<<<< HEAD
        model = reasoning_model

    else:
        # Bind available tools to the LLM.
        model = reasoning_model.bind_tools(
=======
        model = researcher_model

    else:
        # Bind available tools to the LLM.
        model = researcher_model.bind_tools(
>>>>>>> master
            list(TOOLS.values())
        )

    # Invoke the model.
    response = model.invoke(
        messages,
        config=config,
    )

    # Keep the model transcript consistent with the calls we will actually execute.
    if getattr(response, 'tool_calls', None) and len(response.tool_calls) > MAX_CALLS_PER_ROUND:
        print(f'[RESEARCHER] Limiting {len(response.tool_calls)} proposed calls to {MAX_CALLS_PER_ROUND}.', flush=True)
        response.tool_calls = response.tool_calls[:MAX_CALLS_PER_ROUND]

    # Log model decision.
    if getattr(response, "tool_calls", None):
        for call in response.tool_calls[:MAX_CALLS_PER_ROUND]:
            print(
                f"[RESEARCHER] Tool selected: {call['name']}",
                flush=True,
            )
            print(
                f"[RESEARCHER] Arguments: {redact(str(call['args']))}",
                flush=True,
            )
    else:
        print(
            "[RESEARCHER] Research completed. "
            "Preparing findings for Writer.",
            flush=True,
        )

    # Preserve initial messages and append the model response.
    updates = {"messages": [response], "revision_started": True}
    if not state.get('messages'):
        updates['messages'] = [*messages, response]
    elif state.get('review_feedback') and state.get('revision_count', 0) and not state.get('revision_started'):
        updates['messages'] = [*messages[len(state.get('messages', [])):], response]

    # If no more tools are requested, prepare research notes.
    if not getattr(response, "tool_calls", None):

        summary = str(response.content)[:1800]
        prior = state.get('research_notes', '')[:1800]
        updates['research_notes'] = (prior + '\nResearcher summary:\n' + summary).strip()

    return updates


# --------------------------------------------------
# ROUTING
# --------------------------------------------------

def route_research(state: ResearchState) -> str:

    messages = state.get("messages", [])

    if not messages:
        return "writer"

    last_message = messages[-1]

    # Prevent additional tool execution after the limit.
    if state.get("tool_rounds", 0) >= MAX_TOOL_ROUNDS:
        return "writer"

    if getattr(last_message, "tool_calls", None):
        return "approval"

    return "writer"


# --------------------------------------------------
# HUMAN APPROVAL NODE
# --------------------------------------------------

def approval_node(state: ResearchState):

    messages = state.get("messages", [])

    if not messages:
        return {"approved_calls": []}

    calls = getattr(messages[-1], "tool_calls", [])

    approved = []
    web_approval = state.get('web_approval')
    approval_status = state.get('approval_status', '')

    for call in calls:

        if call['name'] not in TOOLS:
            decision = {'action': 'reject', 'feedback': 'This tool is not available to the researcher.'}
        elif call['name'] in READ_TOOLS or (call['name'] == 'tavily_search' and web_approval is True):
            decision = {'action': 'approve'}
        elif call['name'] == 'tavily_search' and web_approval is False:
            decision = {'action': 'reject', 'feedback': 'Web access was rejected for this request.'}
        else:
            pending = {'name': call['name'], 'args': call['args'], 'id': call['id'],
                       'deadline': state.get('approval_deadline')}
            decision = approval_decision(pending, interrupt(pending))
            if call['name'] == 'tavily_search':
                web_approval = decision.get('action') in ('approve', 'edit') if isinstance(decision, dict) else False
                approval_status = decision.get('action', 'reject')

        action = (
            decision.get("action")
            if isinstance(decision, dict)
            else None
        )

        args = (
            decision.get("args")
            if action == "edit"
            else call["args"]
        )

        if (
            action in ("approve", "edit")
            and call["name"] in TOOLS
            and isinstance(args, dict)
        ):

            try:
                TOOLS[call["name"]].args_schema.model_validate(
                    args
                )

                approved.append({
                    **call,
                    "args": args,
                })

                continue

            except Exception as exc:
                feedback = f"Invalid arguments: {exc}"

        else:
            feedback = (
                decision.get("feedback", "Not approved")
                if isinstance(decision, dict)
                else "Not approved"
            )

        # Preserve rejected tool call so the LLM receives feedback.
        approved.append({
            **call,
            "rejection": feedback,
        })

    return {"approved_calls": approved, "web_approval": web_approval, 'approval_status': approval_status}


# --------------------------------------------------
# TOOL EXECUTION NODE
# --------------------------------------------------

def execute_tools(
    state: ResearchState,
    config: RunnableConfig,
):

    results = []
    sources = list(state.get('research_sources', []))
    saved_reports = list(state.get('saved_reports', []))
    web_search_failed = state.get('web_search_failed', False)
    scoped_config = report_tool_config(state, config)

    for call in state.get("approved_calls", []):

        tool_name = call["name"]

        print(
            f"[TOOL START] {tool_name}",
            flush=True,
        )

        try:

            if "rejection" in call:

                output = (
                    "Tool not executed. "
                    f"Human feedback: {call['rejection']}"
                )

                print(
                    f"[TOOL REJECTED] {tool_name}",
                    flush=True,
                )

            else:

                output = TOOLS[tool_name].invoke(
                    call["args"],
                    config=scoped_config if tool_name in READ_TOOLS else config,
                )

                if tool_name == 'tavily_search' and isinstance(output, list):
                    sources.extend({'title': item.get('title', ''), 'url': item.get('url', ''),
                                    'snippet': item.get('snippet', '')} for item in output if isinstance(item, dict) and item.get('url'))
                if tool_name in READ_TOOLS and str(output).startswith(('[', '{')):
                    reports = json.loads(output)
                    if isinstance(reports, dict):
                        reports = [{**reports, 'finding': reports['report'][:1100]}]
                    for report in reports:
                        excerpt = {key: report[key] for key in ('id', 'topic', 'finding', 'sources', 'timestamp', 'created_at')
                                   if key in report}
                        saved_reports = [old for old in saved_reports if old.get('id') != excerpt.get('id')]
                        saved_reports.insert(0, excerpt)

                print(
                    f"[TOOL END] {tool_name}",
                    flush=True,
                )

            if isinstance(output, list):
                compact = [{**item, 'snippet': str(item.get('snippet', ''))[:450]}
                           for item in output[:5] if isinstance(item, dict)]
                content = json.dumps(compact, ensure_ascii=False, default=str)
            else:
                limit = 8000 if tool_name == 'get_research_report' else 2200
                content = str(output)
                if len(content) > limit:
                    content = content[:limit] + '\n[Tool result shortened for context.]'

        except Exception as exc:
            if tool_name == 'tavily_search':
                web_search_failed = True

            content = f"Tool execution failed: {exc}"

            print(
                f"[TOOL ERROR] {tool_name}: {redact(str(exc))}",
                flush=True,
            )

        print(
            f"[TOOL OUTPUT] {redact(content)[:300]}",
            flush=True,
        )

        results.append(
            ToolMessage(
                content=content,
                tool_call_id=call["id"],
                name=tool_name,
            )
        )

    return {
        "messages": results,
        "approved_calls": [],
        "tool_rounds": state.get("tool_rounds", 0) + 1,
        "research_sources": sources,
        "saved_reports": saved_reports[:5],
        "web_search_failed": web_search_failed,
    }
