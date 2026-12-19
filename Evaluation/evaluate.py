"""Capture the workflow and score its first drafts and final answers."""
import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent


def run_stage(label: str, command: list[str]) -> int:
    print(f'\n{label}', flush=True)
    return subprocess.run(command, cwd=ROOT.parent, check=False).returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, default=ROOT / 'workflow_cases.jsonl')
    parser.add_argument('--judge-python', type=Path,
                        default=ROOT / '.venv' / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python'))
    parser.add_argument('--model', help='Override the Ragas judge model.')
    parser.add_argument('--base-url', help='Override the Ragas judge endpoint.')
    parser.add_argument('--approve-web', action='store_true', help='Permit live web search during capture.')
    args = parser.parse_args()
    judge = args.judge_python.resolve()
    if not judge.is_file():
        parser.error('Evaluation Python was not found. Set up Evaluation/.venv or pass --judge-python.')
    if not args.cases.is_file():
        parser.error(f'Workflow dataset not found: {args.cases}')
    if run_stage('Checking judge dependencies', [str(judge), '-c',
                 'from ragas.llms import llm_factory; '
                 'from ragas.metrics.collections import ContextPrecision, ContextRecall, Faithfulness']):
        parser.error('Install Evaluation/requirements.txt into the judge environment.')

    run_id = f'{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}-{uuid4().hex[:8]}'
    output = ROOT / 'results' / run_id
    output.mkdir(parents=True)
    capture = [sys.executable, str(ROOT / 'capture.py'), '--cases', str(args.cases.resolve()),
               '--run-id', run_id]
    if args.approve_web:
        capture.append('--approve-web')
    statuses = {'capture': run_stage('Capturing workflow runs', capture)}
    judge_options = []
    for option, value in (('--model', args.model), ('--base-url', args.base_url)):
        if value:
            judge_options.extend([option, value])

    for stage, suffix in (('first_drafts', 'first-drafts'), ('final_answers', 'samples')):
        dataset = output / f'{run_id}-{suffix}.jsonl'
        if not dataset.is_file() or not dataset.stat().st_size:
            statuses[stage] = 'no samples'
            continue
        statuses[stage] = run_stage(f'Scoring {stage.replace("_", " ")}', [
            str(judge), str(ROOT / 'run.py'), '--cases', str(dataset),
            '--output', str(output / f'{stage}-scores.json'), *judge_options,
        ])

    (output / 'summary.json').write_text(json.dumps(statuses, indent=2) + '\n', encoding='utf-8')
    print(f'\nEvaluation results: {output}')
    return int(any(status != 0 for status in statuses.values()))


if __name__ == '__main__':
    raise SystemExit(main())
