# Ragas evaluation

This replay suite scores recorded answers and the evidence supplied to the writer. It runs separately from Streamlit, FastAPI, and the research database. The included dataset uses synthetic examples so you can try the scoring pipeline without running the agents or live web search.

| Path | Purpose |
| --- | --- |
| `cases.jsonl` | Starter dataset with grounded, incomplete, and general-knowledge examples. |
| `run.py` | Validates the dataset and runs Ragas. |
| `requirements.txt` | Dependencies for the evaluation environment. |
| `results/` | Timestamped JSON reports with per-case scores, skips, and judge errors. Git ignores generated reports. |

## Run from the repository root

```powershell
python -m venv Evaluation/.venv
Evaluation/.venv/Scripts/python.exe -m pip install -r Evaluation/requirements.txt
$env:EVAL_JUDGE_MODEL = 'your-installed-model'
Evaluation/.venv/Scripts/python.exe Evaluation/run.py
```

The judge defaults to Ollama's OpenAI-compatible endpoint at `http://127.0.0.1:11434/v1`. Choose a model that can produce structured output. To use another OpenAI-compatible judge, set `EVAL_JUDGE_BASE_URL` and `EVAL_JUDGE_API_KEY` as needed. That endpoint receives the question, answer, or excerpts required by each metric.

Run `python Evaluation/run.py --validate-only` to check the dataset without installing Ragas or calling a judge.

## Score a recorded agent run

### Capture and score in one command

With Ollama running and both Python environments installed, run from the repository root:

```powershell
.\venv\Scripts\python.exe Evaluation/evaluate.py
```

The command runs the workflow with the application environment, then uses
`Evaluation/.venv` to score first drafts and final answers separately. Each run
creates a directory under `Evaluation/results/` containing samples, workflow
traces, both score reports, and a stage-status summary. Partial results are kept
when a stage fails. Use `--model` to select a judge and `--cases` to select a
workflow dataset. Live web searches require `--approve-web`.

### Run capture and scoring separately

Start Ollama and use the **application** virtual environment to capture runs.
From the repository root:

```powershell
.\venv\Scripts\python.exe Evaluation/capture.py
```

The capture runner executes the research graph with in-memory checkpoints and
a temporary research database. Its starter cases cover document grounding,
missing document evidence, and general knowledge. Web approval is rejected by
default. Pass `--approve-web` to permit live searches for an evaluation run.

The runner prints three paths inside `Evaluation/results/`. The samples file
contains final answers for Ragas, the first-drafts file contains the initial
drafts, and the traces file includes the review decisions, node sequence and
evidence for each draft. An unsuccessful case is recorded in the traces and
omitted from the scoreable samples. Run Ragas against either scoreable file:

```powershell
Evaluation/.venv/Scripts/python.exe Evaluation/run.py --cases Evaluation/results/<timestamp>-samples.jsonl
```

Use the corresponding `-first-drafts.jsonl` file to compare before and after
review. Per-query evidence is captured from writer inputs and combined in
first-seen order when the writer uses multiple source packets. Ragas scores
the combined excerpts, so inspect the trace alongside the scores.

Add a JSONL case with a unique `id`, the question in `user_input`, a human-written `reference`, the agent's final `response`, and the exact excerpts passed to the writer in `retrieved_contexts`. Use `--cases Evaluation/your-cases.jsonl` to score another local dataset. Keep real chat data private and only supply it to a judge you trust.

Faithfulness measures grounding. Context precision measures whether useful passages rank ahead of irrelevant ones. Context recall measures whether the retrieved passages cover the reference answer. Cases with no evidence are marked as skipped. Approval and tool routing need separate workflow checks.

See [Ragas collection metrics](https://docs.ragas.io/en/v0.4.3/howtos/migrations/migrate_from_v03_to_v04/) for the scoring interfaces.
