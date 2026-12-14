from typing import TypedDict, Annotated
import operator
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

class ResearchState(TypedDict, total=False):
    query: str
    plan: str
    is_simple: bool
    research_notes: str
    draft: str
    is_approved: bool
    review_feedback: str
    revision_count: int
    final_output: str
    messages: Annotated[list[AnyMessage], add_messages]
    tool_rounds: int
    approved_calls: list[dict]
    web_approval: bool | None
    research_sources: list[dict]
    research_saved: bool
    revision_started: bool
    supervisor_search_requested: bool
    supervisor_revision_search: bool
    delegation: str
    document_notes: str
    document_chunks: list[dict]
    research_tasks: list[str]
    approved_research_tasks: list[str]
    parallel_results: Annotated[list[dict], operator.add]
    chat_history: list[dict]
    report_thread_id: str | None
    saved_reports: list[dict]
    draft_sources: list[dict]
    coverage_gaps: list[str]
<<<<<<< HEAD
=======
    writer_missing_prose: bool
>>>>>>> master
    covered_objectives: list[str]
    web_search_failed: bool
    documents_attached: bool
    revision_needs_research: bool
    approval_deadline: float | None
    approval_status: str
    followup_queries: list[str]
    supervisor_context: Annotated[list[dict], operator.add]
    model_usage: Annotated[list[dict], operator.add]
