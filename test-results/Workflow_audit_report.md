# Research workflow audit

December 6, 2026. Live graph runs used the installed default Ollama model, `llama3.2:latest`, with a 55-second timeout per model request. The audit reused the production graph and uploaded the actual handbook bytes through `make_payload`. It isolated research records and checkpoints and left the application code unchanged. Controlled checks used synthetic data where noted.

## Findings and polishing priorities

1. **Fix document evidence before tuning prompts.** The 127,863-byte handbook loads into 71 chunks. Retrieval picks eight and sorts them back into document order, after which the writer and reviewer see only the first 2,500 characters. For CORS, the lookup selected chunks 33–35, but the writer saw only chunks 2 and 6. For transactions it saw chunks 1 and 24 out of eight selected. Give the writer and reviewer the same ranked, bounded evidence bundle and retain filename and chunk references. Add a separate chapter-based summary path for full-handbook requests.
2. **Separate general knowledge, document-only and current research.** The CPU explanation reached the writer directly, but the reviewer demanded citations, triggered research, and eventually approved a response with a physics error and internal tool text. The follow-up resolved “that speed” but demanded web approval for another general explanation. Document-only requests also called the saved research database. Set an explicit evidence policy at planning time and apply it consistently to review and revision.
3. **Use source references the graph can verify.** The transactions question ran through three writer attempts and was rejected each time for external URLs. Give the writer stable evidence IDs and render citations from approved records. Validate those IDs after review and polishing. Distinguish a formatting correction from a real evidence gap.
4. **Handle missing evidence explicitly.** The retrieval check returned eight chunks for “lunar station access code” despite the handbook being about FastAPI. Require meaningful relevance and let the graph say the uploaded material does not answer a question.
5. **Align model configuration with the README.** The fallback wrapper worked when a model failure was simulated, but the active writing model had no fallback because initialization passes `use_secondary=False`. Add a startup indication of the active model roles. Give web tool failures a distinct result from an empty search.
6. **Make the trace persist in Streamlit.** The app displays completed nodes during execution and then reruns. The completed chat does not preserve the trace. Keep a short event list per turn, including durations, approval decisions, and evidence counts. Align the upload widget's displayed limit with the loader's limit.

## Live Ollama cases

| Query | Workflow and result |
| --- | --- |
| Why CPUs rarely sustain 6 GHz | Direct writer, reviewer rejection, research and rewrite, then approval in 39.4 s. The final answer incorrectly said wavelength increases with frequency and included internal tool JSON. The graph completed, but the answer failed content review. |
| Why sustaining that speed is harder with all cores active | The planner understood the previous topic, proposed three web searches, and ended with no evidence after rejection in 2.5 s. Rejection worked. Routing was unnecessarily restrictive for a conceptual follow-up. |
| Explain flush, commit, rollback and refresh from the upload | The researcher searched the empty local report database. Three draft attempts repeated external links outside the retrieved records. The graph stopped with a limitation in 26.3 s, without giving the handbook answer. |
| Summarize the entire handbook in eight bullets | Repeated local database lookup and drafting across three attempts. The reviewer flagged missing testing coverage and issues with production content. The graph stopped with a limitation in 65.5 s. |
| Ask for a lunar station access code using only the handbook | The graph offered an unrelated web search despite the document-only instruction. The audit rejected it. After 55.7 s and three reviews, the answer gave a generic limitation instead of saying the handbook does not contain the code. |
| Ask about recent Python changes, then reject web access | The graph proposed three searches, paused, and immediately returned a clear limitation after rejection. No searches ran. Total 1.7 s. |
| Edit the proposed Python web searches | The edited search ran, followed by an automatically authorized ReAct search. Ten sources reached the graph, and the first draft passed review in a 44.1 s run. The final answer cited the Python 3.13 release page for the Python 3.14 release date despite retrieving the correct release page. URL validation alone missed the mismatch. |

All seven live cases reached a final graph response. The original audit process then exited with a Windows cleanup error because its temporary SQLite file remained open. The runner now explicitly closes its connections before removing the temporary directory. A repeat of the live web rejection case finished in 2.5 s and exited with code 0.

## Controlled and integration checks

| Check | Observed behavior |
| --- | --- |
| SQLite history, explicit save, FTS, Markdown export | History persisted, report search was empty before save, and explicit save made the report searchable and created a Markdown file. |
| SQLite checkpoint reopen | A pending parallel web approval survived reopening the database connection. Reject resumed the graph and returned the no-evidence answer. |
| Parallel search approval | With a stub search backend, approve executed both originals, edit executed both replacements, reject executed zero searches, and merge deduplicated the common source URL. |
| Streamlit | Initial render passed. With a stub planner, submitting a question displayed approval, and rejection resumed the graph and displayed the answer. The test runner held a SQLite file handle during Windows temp cleanup, after the UI assertions passed. |
| Model fallback | A stub primary raised a load failure and the fallback was invoked. The actual writing configuration has no active fallback. No live out-of-memory condition was forced. |
| Citation guard and revision cap | A retrieved URL followed by a period passed. An unknown URL routed to the writer twice and to the polisher on the third rejection. Compilation passed. |
| Filesystem MCP | The live server announced read-only mode and the correct folder. Discovery exposed list, read and search, listing returned the existing export, reading it returned 6,000 characters, and the client rejected an outside path. The search tool was discovered but was not exercised by this direct MCP check. |

Raw outputs are in `Workflow_audit_live.txt` and `Workflow_audit_checks.txt`. Reproduce the live cases with `venv\Scripts\python.exe -u workflow_audit.py`. Optional case names select a subset.

## Follow-up fixes

- The handbook now has a document-only route. Targeted retrieval gives the writer and reviewer the same ranked evidence. Whole-document summaries sample chapter excerpts and distribute them across the requested bullets. The missing-information case returns a document-specific limitation without opening web approval.
- The live SQLAlchemy lookup returned all four definitions on the first reviewed draft. The conceptual CPU follow-up also reached the writer without web access. The default model still produced an imprecise voltage explanation in one retest, so routing success is distinct from factual accuracy.
- The first revised web run ended at the revision limit. After expanding the snippets, the edited Python search returned an approved answer with rendered source links in 19.8 seconds. Source IDs validate which records are cited. Claim support still depends on the reviewer, and some references in the live answer are weaker secondary sources.
- Controlled checks passed for CORS retrieval, source-ID rendering, secondary writing fallback on simulated failure, and Streamlit approval rejection with a persisted trace.
- The final serial handbook run returned eight concise bullets in 8.4 seconds on its first reviewed draft. The bullet text covered the early API material, database and security topics, testing, deployment, observability, and production checks. The final response included the uploaded filename.
