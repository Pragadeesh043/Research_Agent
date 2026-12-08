# Local LangGraph research workflow

Run the terminal workflow with the installed Ollama model and a Tavily API key:

```powershell
$env:OLLAMA_MODEL = 'llama3.2:latest'
$env:TAVILY_API_KEY = 'your-key'
py main.py "Explain the latest Gemma release"
```

Optional local fallback and per-request timeout:

```powershell
$env:OLLAMA_SECONDARY_MODEL = 'another-installed-model'
$env:OLLAMA_REQUEST_TIMEOUT = '120'
```

Attach up to five local UTF-8 Markdown or text files (10 MB maximum per file):

```powershell
py main.py "Summarize this document" --document .\notes.md
```

The document loader chunks the complete file and selects excerpts relevant to the query from anywhere in it. The same backend accepts uploaded file bytes through `run(query, uploaded_documents=[(filename, bytes)])` and the Streamlit UI.

The primary model handles planning, research, and review. Set `OLLAMA_SECONDARY_MODEL` to use a separate writing model. If its request fails or times out, writing falls back to the primary model. Final formatting resolves reviewed source references without a model call.

With documents attached, the graph answers from uploaded evidence. Targeted questions use ranked excerpts. Full-document summaries sample across chapters, and missing passages produce a clear limitation.

The graph displays its agent transitions. Database and read-only MCP reads do not require approval; the first web search pauses for approval, editing, or rejection. Uploaded documents are treated as user-provided sources; the workflow can research them without a web search. Research is saved only when you request it.

For a multi-part web question, the planner can propose two or three focused searches. The terminal shows them together for one approval. Approved searches run as parallel LangGraph branches, then their source records are merged before the ReAct researcher evaluates gaps. Editing the batch accepts JSON such as `{"queries": ["official release notes", "official model card"]}`. Rejecting it leaves web access disabled for that request.

Before writing, the workflow selects a bounded set of source records across the plan's topics. Local research retrieval requires topic overlap, and repeated researcher summaries are capped so a large parallel result does not overflow the secondary model's prompt.

## Persistent sessions, database, and MCP

The terminal now stays open after each answer. Use `/save` to save the most recent completed report to `research.sqlite3`, `/history` to inspect turns, `/new` for a new conversation, and `/exit` to quit. The active conversation ID and pending graph approvals survive process restarts through SQLite checkpoints. An ordinary answer is not saved as a research report. Existing `research_notes.jsonl` entries are imported once and the original file is retained as a backup.

The app starts a local Python MCP server over stdio to search and read SQLite reports. Explicit saves use a separate server session with the write tool enabled. The researcher has access to search and read only. Enter `/report <id>` in the terminal or Streamlit chat to read a saved report by its ID. Existing SQLite reports remain available, and saves create no Markdown exports. LangGraph checkpoints and chat history still use SQLite directly.

## Streamlit chat

Web approval expires after 30 seconds. On expiry, the workflow attempts an
offline answer and explains when it cannot verify current details. A pending
approval is checked again when the app reopens. In Streamlit, **Reset context**
keeps visible chat history and saved reports but excludes earlier turns from
future model prompts. The context panel shows Ollama's measured input and
output tokens for the latest and largest measured model calls in the current turn.

In the terminal, use `python main.py --trace-handoffs` for longer, redacted
handoff previews. Research revisions can request up to two distinct, targeted
follow-up searches per turn through the supervisor.

Install `requirements.txt`, then run `streamlit run streamlit_app.py`. The chat shows completed graph nodes, review verdicts, conversation history, a rough context estimate, document upload, and tool approval controls. Pending approvals resume from SQLite.

## Workflow evaluation

Run `python -m unittest -v test_workflow_routing` for deterministic routing and approval checks. It uses no live model or web searches.

With Ollama running, use `python -u workflow_audit.py postgres` for the exact PostgreSQL/SQLite regression, or omit case names to run the full suite. The live suite authorizes public searches for the FFmpeg and edited Python cases, prints graph events, timing, review feedback and answers, and uses temporary research storage. It exits nonzero if a route or completion check fails. Inspect the answers for factual quality separately from reviewer approval.

