# Local research assistant

This project is a research chatbot built to explore how agents collaborate with LangGraph. It uses a local Ollama model to plan and write answers, works with uploaded documents and saved research, and asks for permission before the first live web search in a turn. Streamlit shows workflow activity, review decisions, and measured model context usage.

## Tech stack

| Technology | Role |
| --- | --- |
| Python | Implements graph nodes, routing, validation, and storage. |
| LangGraph | Runs the stateful workflow, parallel searches, review loops, and resumable approvals. |
| LangChain and `ChatOllama` | Connect the agents to Ollama, expose tools to the model, and parse structured responses. |
| Ollama | Runs planning, research, writing, and review model calls locally. |
| Pydantic | Defines structured model outputs and validates tool arguments. |
| Tavily | Retrieves web search results and excerpts for approved research. |
| Streamlit | Provides chat, document upload, approval controls, and workflow activity. |
<<<<<<< HEAD
=======
| FastAPI and HTTPX | FastAPI validates and executes requests. Streamlit uses HTTPX to call it. |
>>>>>>> master
| SQLite and FTS5 | Store conversations, graph checkpoints, uploaded documents, and searchable reports. |
| Model Context Protocol (MCP) | Exposes saved-report operations through a local Python server over standard input and output. |

## Run the app

<<<<<<< HEAD
Start Ollama and make sure the model you select is installed. From the project directory, run:
=======
Start Ollama and make sure the model you select is installed. From the project directory, start FastAPI in the first terminal:
>>>>>>> master

```powershell
python -m pip install -r requirements.txt
$env:OLLAMA_MODEL = 'qwen3.5:4b'
# Set TAVILY_API_KEY in your environment if you want to use live search.
<<<<<<< HEAD
python -m streamlit run streamlit_app.py
```

=======
python -m uvicorn api:app --host 127.0.0.1 --port 8000 --workers 1
```

In a second terminal with the virtual environment active, start Streamlit:

```powershell
python -m streamlit run streamlit_app.py
```

Streamlit sends chat, document, approval, and report requests over HTTP. Set `RESEARCH_API_URL` in the Streamlit process if FastAPI uses a different address. It defaults to `http://127.0.0.1:8000`. Set `RESEARCH_API_TIMEOUT` to change the 900-second request timeout.

>>>>>>> master
- Choose **New Chat** or reopen a chat from the sidebar. A chat link identifies its workspace, including its transcript, attachments, and pending approval.
- Use **Upload Document** beside the composer to stage up to five UTF-8 Markdown or text files, each up to 10 MB. Sending the next prompt commits additions and removals for that chat.
- Use the **Workflow Guide** in the sidebar to review the project concepts. The context panel reports Ollama's measured input and output tokens for the latest and largest measured calls in the turn.
- Use **Reset context** to clear attachments and exclude earlier turns from future prompts. The visible transcript and saved reports remain available.
- Use **Save last approved research** to add a report to the archive. Enter `/report <id>` to open a saved report by ID. Automatic report recall is scoped to the current chat.

`OLLAMA_REQUEST_TIMEOUT` controls the per-request timeout. The model wrapper supports a secondary writing model, but the current wiring creates the writer with `use_secondary=False`.

<<<<<<< HEAD
The terminal entry point defines `/save`, `/report <id>`, `/history`, `/new`, and `/exit`, plus `--document` and `--trace-handoffs`. Its current startup block calls `migrate_legacy()` while the import and implementation are commented out, so use the Streamlit entry point to run the application as it stands.
=======
The terminal entry point defines `/save`, `/report <id>`, `/history`, `/new`, and `/exit`, plus `--document` and `--trace-handoffs`.

## FastAPI

Start Ollama, activate the project virtual environment, install `requirements.txt`, and run one API worker on loopback:

```powershell
python -m uvicorn api:app --host 127.0.0.1 --port 8000 --workers 1
```

Open [Swagger UI](http://127.0.0.1:8000/docs) for the request and response schemas. The FastAPI worker owns graph execution and SQLite access for Streamlit and other HTTP clients. Use one workflow process per SQLite database. This API is intended for local use and has no authentication.

The following PowerShell example creates a chat, asks a question, approves research if requested, and saves the completed answer if it passed review. Make the approval request within the deadline returned by the API.

```powershell
$api = 'http://127.0.0.1:8000/v1/chats'
$chat = Invoke-RestMethod -Method Post -Uri $api
$uri = "$api/$($chat.chat_id)"
$turn = Invoke-RestMethod -Method Post -Uri "$uri/turns" -ContentType 'application/json' `
    -Body (@{query = 'Research the latest Python release'} | ConvertTo-Json)
while ($turn.status -eq 'approval_required') {
    $id = $turn.approval.interrupt_id
    $turn = Invoke-RestMethod -Method Post -Uri "$uri/approvals/$id" -ContentType 'application/json' `
        -Body '{"action":"approve"}'
}
$turn.answer
$saved = Invoke-RestMethod -Method Post -Uri "$uri/reports"
Invoke-RestMethod -Uri "$uri/reports/$($saved.report_id)"
```

- `GET /v1/chats/{chat_id}` retrieves the transcript, attachment names, and pending approval. After a restart, use this endpoint to recover the interrupt ID and resume. Approvals past their deadline continue via the offline path.
- Upload a file with `POST /v1/chats/{chat_id}/documents` using the multipart field `file`. Remove it with `DELETE /v1/chats/{chat_id}/documents/{name}`.
- Use `reject` to decline a search or `edit` with replacement `args` to change a proposed search. An unknown chat returns HTTP 404. An overlapping operation or stale approval returns HTTP 409.
- Streamlit shows a working indicator while an HTTP request is in progress. Activity summaries arrive when the API finishes the turn or pauses for approval.

Run `python -m unittest -v test_workflow_api` for the HTTP and Streamlit regression checks using temporary SQLite storage.


>>>>>>> master

## How it works

Each question starts with a fresh set of working fields in `ResearchState`, such as the question, plan, evidence, permissions, draft, and review feedback. Nodes return updates to those fields. LangGraph merges the updates and applies the next routing rule. Parallel results append to the state, so each search worker can contribute its own findings.

| Step | What happens |
| --- | --- |
| Planner | Classifies the question and proposes search tasks when needed. Python also checks for explicit research requests and freshness signals. |
| Supervisor dispatch | Retrieves passages from attached documents or looks up saved reports in the current chat. It routes to direct writing, research, or approval for the proposed web queries. |
| Parallel research | Following approval, LangGraph sends one query per worker and merges their results, removing duplicate URLs. |
| Researcher | Uses the evidence to produce notes or propose another tool call. The graph checks permission, executes allowed calls, and returns results or errors to the researcher. |
| Supervisor follow-up | Uses the question, plan, reviewer feedback, and compact handoff history to target a missing topic. Python checks for duplicate queries and limits the turn to two tracked follow-up attempts. |
| Writer | Chooses a strategy based on available evidence. For web research, it drafts findings per objective and associates them with supplied source IDs. |
| Reviewer | Checks the draft against the evidence mode. It can approve a useful answer, ask for a rewrite, or identify a gap that needs more research. |
| Polisher | Resolves citation IDs to links and formats the final response in Python. If review reaches its limit without approval, it can return an evidence limitation and relevant excerpts. |

```mermaid
flowchart TD
    A["Question and optional documents"] --> P["Planner"]
    P --> D["Supervisor dispatch"]
    D -->|"Direct answer or document excerpts"| W["Writer"]
    D -->|"Planned web searches"| H["Web approval"]
    D -->|"Research without a batch"| R["Researcher"]
    D -->|"No relevant document passage"| N["Evidence limitation"]
    H -->|"Approved"| S["Parallel search workers"]
    S --> M["Merge source records"]
    M --> R
    H -->|"Expired, or declined with saved evidence"| W
    H -->|"Declined without saved evidence"| N
    R --> K["Supervisor checks tool proposals and evidence"]
    K -->|"Tool proposed"| T["Check permission and execute"]
    T -->|"Initial research"| R
    T -->|"Revision search or expiry"| W
    K -->|"Ready to draft"| W
    K -->|"Evidence unavailable"| N
    W --> V["Reviewer"]
    V -->|"Rewrite"| W
    V -->|"Evidence gap and budget available"| F["Supervisor follow-up"]
    F -->|"Search proposed"| T
    F -->|"No new search"| W
    V -->|"Approved or review limit reached"| O["Polisher"]
    N --> E["Final output"]
    O --> E
```

A web approval has a **30-second deadline**. The graph checkpoints the pending decision and rechecks its deadline on resume. An expired request can proceed with available local evidence and stable background, with any unverified current details stated explicitly. Local report reads use their own permission path. Web permission granted for the turn can carry forward to further searches in that turn.

## Database and MCP

`research.sqlite3` holds three kinds of data: **graph execution state**, **the chat workspace**, and **the research archive**. The app and checkpointer access SQLite directly for conversation and execution state. Report operations go through the local MCP server. The researcher receives read tools, and the host enables the save tool for an explicit save request.

```mermaid
flowchart LR
<<<<<<< HEAD
    UI["Streamlit chat"] --> G["Compiled LangGraph workflow"]
    G --> C["SqliteSaver"]
    C --> CT["checkpoints and writes"]
    UI --> CW["Chat workspace tables"]
    G --> MCP["MCP report search and retrieval"]
    UI -->|"Explicit save or report lookup"| MCP
=======
    UI["Streamlit chat"] -->|"HTTP requests"| API["FastAPI"]
    API --> G["Compiled LangGraph workflow"]
    G --> C["SqliteSaver"]
    C --> CT["checkpoints and writes"]
    API --> CW["Chat workspace tables"]
    G --> MCP["MCP report search and retrieval"]
    API -->|"Explicit save or report lookup"| MCP
>>>>>>> master
    MCP --> R["reports"]
    R -->|"Insert and delete triggers"| F["reports_fts"]
    F -->|"Ranked matches"| MCP
```

### Chat workspace and reports

| Table | What one row represents and how it is used |
| --- | --- |
| `sessions` | A conversation identified by its thread ID, with creation time and an active flag. |
| `chat_activity` | The first prompt and start time for a chat. The sidebar can use the prompt as a title even before an answer is finished. |
| `chat_documents` | One attached file per chat and filename. Stores the file bytes so reopening the chat restores committed attachments. |
| `turns` | One completed question and answer, with its thread ID and timestamp. Used for visible history and recent model history. |
| `turn_traces` | The workflow event list for a completed turn, linked by turn ID. |
| `pending_traces` | The activity list for an interrupted turn, associated with its thread and interrupt ID. It lets the UI continue the trace after resuming the approval. |
| `context_boundaries` | The last turn ID before a context reset. Future model history starts after that ID. |
| `reports` | One explicitly saved answer with a report ID, originating thread, topic, report text, source metadata, and timestamp. |
| `reports_fts` | A virtual full-text search index over report topics and text. SQLite uses it to find and rank matching reports. The report text itself lives in `reports`. |

### LangGraph and SQLite internals

| Table | Purpose |
| --- | --- |
| `checkpoints` | LangGraph snapshots for a thread. They store the state used to resume execution, including pending approvals. |
| `writes` | Intermediate writes recorded by the LangGraph checkpointer for graph tasks. Several writes can belong to a single turn. |
| `reports_fts_config` | Internal configuration for the FTS5 virtual table. |
| `reports_fts_data` | FTS5 index data and segment storage. |
| `reports_fts_docsize` | Token counts per indexed row, used by FTS5. |
| `reports_fts_idx` | An internal lookup index for FTS5 segments. |
| `sqlite_sequence` | SQLite's record of the latest automatic ID for tables using `AUTOINCREMENT`, such as `turns`. |

SQLite may display `research.sqlite3-wal` and `research.sqlite3-shm` beside the database while the app runs. They support write-ahead logging and are files rather than tables.

## Where to read the code

| Path | Start here for |
| --- | --- |
| [graph.py](graph.py), [state.py](state.py) | Node wiring, conditional routing, and shared state. |
| [agents/](agents/) | Planning, delegation, parallel research, tool execution, writing, review, and formatting. |
| [tools/](tools/) | Document retrieval, evidence selection, Tavily, SQLite, and the MCP server and client. |
| [models/](models/), [prompts/](prompts/), [schemas/](schemas/) | Model configuration, instructions, and structured outputs. |
<<<<<<< HEAD
| [streamlit_app.py](streamlit_app.py), [main.py](main.py) | Frontend entry points and shared turn functions. |
| [utils/workflow_runtime.py](utils/workflow_runtime.py) | Approval deadlines, handoff previews, and stream logging. |
=======
| [web_api/](web_api/) | FastAPI routes, error handling, and HTTP request and response schemas. |
| [frontend/](frontend/) | Streamlit chat, the HTTP client, and the in-app guide. |
| [services/](services/) | Chat execution, approval resumption, turn state, context reset, and report saving. |
| [api.py](api.py), [streamlit_app.py](streamlit_app.py), [main.py](main.py) | API, Streamlit, and terminal launchers. |
| [utils/workflow_runtime.py](utils/workflow_runtime.py) | Approval deadlines, handoff previews, and stream logging. |


>>>>>>> master
