# Workflow evaluation — December 7, 2026

The deterministic suite passed all four tests. It found that the freshness
guard recognized “recent” but missed “recently,” allowing a planner mistake
to bypass approval. The guard now recognizes both forms.

## Live observations

The live suite used the default local model, `llama3.2:latest`, and recorded
graph events, reviewer feedback, elapsed time, and full answers in
`Workflow_evaluation_live.txt`. A successful automated output check means
the graph produced an approved answer or an expected limitation. It does
not establish factual accuracy.

- **PostgreSQL and SQLite:** Direct to the writer, approved on the first
  attempt in 21.2 seconds. Manual review found two material errors despite
  approval. SQLite is public domain, and it supports multiple threading modes.
  [SQLite copyright](https://www.sqlite.org/copyright.html)
  [SQLite threading modes](https://www.sqlite.org/threadsafe.html)
- **TCP and UDP; stacks and queues:** The first pass sent both conceptual
  comparisons to research. This exposed conflicting planner wording. The
  schema and prompt now describe whether external evidence is required,
  without equating it with request complexity.
  A live retest still routed both to research. Clearer wording alone did
  not change this model's decisions. Retest trace: `Workflow_evaluation_retest.txt`.
- **FFmpeg history:** Passed the approval routing check. The first two
  drafts failed the answer and citation guard, and the reviewer found
  insufficient milestone detail in the third. The run ended with retrieved
  excerpts instead of an approved timeline after 89.4 seconds. This remains
  an answer-quality failure.
- **CPU explanation and follow-up:** Both ran through the writer and
  reviewer without opening web approval. They completed in 9.6 and
  10.4 seconds respectively.
- **FastAPI handbook:** The lookup covered all four requested SQLAlchemy
  operations in 18.8 seconds. The summary returned eight bullets with
  testing, deployment, and observability coverage in 22.8 seconds. The
  off-topic question immediately returned the document limitation.
- **Python web rejection:** The graph paused for approval and then
  ended with the expected limitation. No parallel search ran.
- **Python edited search:** The replacement query executed. After three
  reviews the graph returned source excerpts, so the answer check failed.

The baseline passed 7 of 11 automated case checks. The two conceptual
comparison mistakes account for both routing failures. FFmpeg and the edited
Python search reached the right route but failed to deliver approved answers.
