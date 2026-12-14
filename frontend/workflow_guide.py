"""Content for the Streamlit workflow guide."""

GUIDE = """
## How this project works

The planner picks a path for each question. General knowledge and uploaded
documents can go straight to the writer. Web research pauses for approval.
The reviewer can request a rewrite or more evidence. The polisher formats
the approved draft and resolves citations.

### Agent techniques

| Technique | How this project uses it | Where to read |
| --- | --- | --- |
| Plan and execute | The planner classifies the request and proposes focused searches. | `agents/planner_agent.py` |
| Router and supervisor | The supervisor delegates document retrieval, saved research recall, approved web searches, and targeted follow-ups. The reviewer owns draft quality. | `graph.py`, `agents/supervisor_agent.py` |
| ReAct | The researcher alternates between model responses, tool calls, and tool results until it has findings or reaches its tool budget. | `agents/researcher_agent.py` |
| Parallel research | Approved searches fan out into independent branches. The merge step deduplicates source URLs. | `agents/parallel_research.py` |
| Reflection and adaptive planning | The reviewer evaluates the draft. A writing fix goes back to the writer. A missing fact or time period can trigger more research. | `agents/reviewer_agent.py`, `graph.py` |
| Human approval | The graph pauses before initial web access so you can approve, edit, or reject the proposed search. | `agents/parallel_research.py`, `streamlit_app.py` |
| Document retrieval and summary | A project loader chunks TXT and Markdown. It ranks passages for targeted questions and samples chapter excerpts for summaries. | `tools/document_loader.py` |
| Model fallback | An optional secondary writing model falls back to the primary model if its request fails. | `models/ollama_models.py` |
| Guardrails | Tool arguments and citation IDs are validated. Tool rounds and reviews are bounded. An unapproved draft can fall back to labeled source excerpts. | `agents/researcher_agent.py`, `agents/reviewer_agent.py`, `agents/polisher_agent.py` |
| Research memory and MCP | A local MCP server exposes SQLite full-text search and report retrieval. The host enables the save tool only for explicit saves. | `tools/research_db.py`, `tools/research_mcp.py`, `tools/research_mcp_server.py` |

### LangGraph modules and methods

| Module or API | Role in the workflow |
| --- | --- |
| `langgraph.graph.StateGraph`, `START`, `END` | Define the shared state graph and its entry and exit points. |
| `add_node()`, `add_edge()`, `add_conditional_edges()`, `compile()` | Register agents, connect steps, choose routes, and build the runnable graph. |
| `langgraph.graph.message.add_messages` | Merge message updates into the tool conversation. |
| `langgraph.types.Send` | Give each parallel search branch its own input. The state reducer combines the results. |
| `langgraph.types.interrupt`, `Command(resume=...)` | Pause to ask for a decision and resume with the answer. |
| `langgraph.types.Overwrite` | Reset accumulated parallel results when a new question starts. |
| `langgraph.checkpoint.sqlite.SqliteSaver`, `thread_id` | Persist execution state by conversation, including pending approvals. Saved research reports live in separate SQLite tables. |
| `graph.stream(stream_mode="updates")`, `graph.get_state()` | Show completed steps and inspect pending interrupts and the final result. |

### LangChain modules and methods

| Module or API | Role in the workflow |
| --- | --- |
| `langchain_ollama.ChatOllama`, `invoke()` | Run the local model for planning, research, writing, and review. |
| `with_structured_output()` and Pydantic | Turn planner and reviewer responses into typed decisions the graph can route on. |
| `bind_tools()`, `langchain_core.tools.tool` | Give the researcher typed tool definitions for web, database, and read-only filesystem operations. |
| `langchain_core.messages` | Use system and human messages for prompts, AI messages for model responses and tool calls, and tool messages for results. |
| `langchain_core.runnables.RunnableConfig` | Pass execution configuration through nodes, model calls, and tools. |
| `langchain_core.callbacks.BaseCallbackHandler` | Report model and tool activity in the terminal workflow. |

### Try it in the Chat tab

Ask a conceptual question and inspect its **Workflow activity**. Then ask a
question that needs recent sources and compare the path after approving or
rejecting web access. Upload the FastAPI handbook and compare a targeted
lookup with a whole-document summary.
"""
