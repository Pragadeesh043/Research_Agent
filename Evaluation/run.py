# """Score recorded question, answer, and evidence samples with Ragas."""
# import argparse
# import asyncio
# import json
# import math
# import os
# from datetime import datetime, timezone
# from pathlib import Path

# ROOT = Path(__file__).resolve().parent


# def load_cases(path: Path) -> list[dict]:
#     cases = []
#     ids = set()
#     for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
#         if not line.strip():
#             continue
#         item = json.loads(line)
#         if not isinstance(item, dict) or any(
#             not isinstance(item.get(key), str) or not item[key].strip()
#             for key in ('id', 'user_input', 'reference', 'response')
#         ):
#             raise ValueError(f'Line {number} needs nonempty id, user_input, reference, and response strings.')
#         contexts = item.get('retrieved_contexts')
#         if not isinstance(contexts, list) or not all(isinstance(text, str) and text.strip() for text in contexts):
#             raise ValueError(f'Line {number} needs a retrieved_contexts list of nonempty strings.')
#         if item['id'] in ids:
#             raise ValueError(f'Duplicate case ID: {item["id"]}')
#         ids.add(item['id'])
#         cases.append(item)
#     if not cases:
#         raise ValueError('The dataset has no cases.')
#     return cases


# async def score_cases(cases: list[dict], model: str, base_url: str) -> list[dict]:
#     from openai import AsyncOpenAI
#     from ragas.llms import llm_factory
#     from ragas.metrics.collections import ContextPrecision, ContextRecall, Faithfulness

#     rows = []
#     async with AsyncOpenAI(base_url=base_url, api_key=os.getenv('EVAL_JUDGE_API_KEY') or 'ollama',
#                            timeout=120, max_retries=0) as client:
#         llm = llm_factory(model, client=client)
#         metrics = {
#             'faithfulness': Faithfulness(llm=llm),
#             'context_precision': ContextPrecision(llm=llm),
#             'context_recall': ContextRecall(llm=llm),
#         }
#         for case in cases:
#             context = case['retrieved_contexts']
#             row = {'id': case['id'], 'scores': {}, 'errors': {}}
#             rows.append(row)
#             if not context:
#                 row['skipped'] = 'No retrieved evidence for these metrics.'
#                 continue
#             for name, metric in metrics.items():
#                 key = 'response' if name == 'faithfulness' else 'reference'
#                 try:
#                     result = await metric.ascore(user_input=case['user_input'], retrieved_contexts=context,
#                                                  **{key: case[key]})
#                     if not math.isfinite(result.value):
#                         raise ValueError('Judge returned a non-finite score.')
#                     row['scores'][name] = result.value
#                 except Exception as exc:
#                     row['errors'][name] = type(exc).__name__
#                     print(f"{case['id']}: {name} failed ({type(exc).__name__}).")
#     return rows


# def main() -> int:

#     parser = argparse.ArgumentParser(description=__doc__)
#     parser.add_argument('--cases', type=Path, default=ROOT / 'cases.jsonl')
#     parser.add_argument('--validate-only', action='store_true')
#     args = parser.parse_args()
#     try:
#         cases = load_cases(args.cases)
#     except (OSError, ValueError) as exc:
#         parser.error(str(exc))
#     if args.validate_only:
#         print(f'Validated {len(cases)} cases.')
#     model = os.getenv('EVAL_JUDGE_MODEL')
#     if not model:
#         parser.error('Set EVAL_JUDGE_MODEL to the judge model name.')
#     base_url = os.getenv('EVAL_JUDGE_BASE_URL', 'http://127.0.0.1:11434/v1')
#     try:
#         rows = asyncio.run(score_cases(cases, model, base_url))
#     except ImportError as exc:
#         parser.error(f'Install Evaluation/requirements.txt first ({exc}).')
#     output = ROOT / 'results' / f'{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.json'
#     output.parent.mkdir(exist_ok=True)
#     output.write_text(json.dumps({'dataset': args.cases.name, 'judge_model': model, 'cases': rows},
#                                  indent=2, allow_nan=False) + '\n', encoding='utf-8')
#     print(f'Results written to {output}')
#     return int(any(row['errors'] for row in rows))


# if __name__ == '__main__':
#     raise SystemExit(main())


"""Score recorded question, answer, and evidence samples with Ragas."""
import argparse
import asyncio
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_JUDGE_MODEL = 'qwen3.5:4b'
DEFAULT_OLLAMA_BASE_URL = 'http://127.0.0.1:11434/v1'


def load_cases(path: Path) -> list[dict]:
    cases = []
    ids = set()
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict) or any(
            not isinstance(item.get(key), str) or not item[key].strip()
            for key in ('id', 'user_input', 'reference', 'response')
        ):
            raise ValueError(f'Line {number} needs nonempty id, user_input, reference, and response strings.')
        contexts = item.get('retrieved_contexts')
        if not isinstance(contexts, list) or not all(isinstance(text, str) and text.strip() for text in contexts):
            raise ValueError(f'Line {number} needs a retrieved_contexts list of nonempty strings.')
        if item['id'] in ids:
            raise ValueError(f'Duplicate case ID: {item["id"]}')
        ids.add(item['id'])
        cases.append(item)
    if not cases:
        raise ValueError('The dataset has no cases.')
    return cases


async def score_cases(cases: list[dict], model: str, base_url: str) -> list[dict]:
    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import ContextPrecision, ContextRecall, Faithfulness

    rows = []
    async with AsyncOpenAI(
        base_url=base_url,
        api_key=os.getenv('EVAL_JUDGE_API_KEY') or 'ollama',
        timeout=120,
        max_retries=0,
    ) as client:
        llm = llm_factory(
            model,
            provider='openai',
            client=client,
            temperature=0,
            max_tokens=4096,
            extra_body={'think': False},
        )
        metrics = {
            'faithfulness': Faithfulness(llm=llm),
            'context_precision': ContextPrecision(llm=llm),
            'context_recall': ContextRecall(llm=llm),
        }
        for case in cases:
            context = case['retrieved_contexts']
            row = {'id': case['id'], 'scores': {}, 'errors': {}}
            rows.append(row)
            if not context:
                row['skipped'] = 'No retrieved evidence for these metrics.'
                continue
            for name, metric in metrics.items():
                key = 'response' if name == 'faithfulness' else 'reference'
                try:
                    result = await metric.ascore(
                        user_input=case['user_input'],
                        retrieved_contexts=context,
                        **{key: case[key]},
                    )
                    if not math.isfinite(result.value):
                        raise ValueError('Judge returned a non-finite score.')
                    row['scores'][name] = result.value
                except Exception as exc:
                    row['errors'][name] = f'{type(exc).__name__}: {exc}'
                    print(f"{case['id']}: {name} failed ({type(exc).__name__}: {exc}).")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, default=ROOT / 'cases.jsonl')
    parser.add_argument('--model', default=os.getenv('EVAL_JUDGE_MODEL', DEFAULT_JUDGE_MODEL))
    parser.add_argument('--base-url', default=os.getenv('EVAL_JUDGE_BASE_URL', DEFAULT_OLLAMA_BASE_URL))
    parser.add_argument('--validate-only', action='store_true')
    parser.add_argument('--output', type=Path, help='Score report path under Evaluation/results.')
    args = parser.parse_args()
    results = ROOT / 'results'
    if args.output and not args.output.resolve().is_relative_to(results.resolve()):
        parser.error('Score reports must be saved under Evaluation/results.')
    try:
        cases = load_cases(args.cases)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.validate_only:
        print(f'Validated {len(cases)} cases.')
        return 0

    try:
        rows = asyncio.run(score_cases(cases, args.model, args.base_url))
    except ImportError as exc:
        parser.error(f'Install Evaluation/requirements.txt first ({exc}).')
    output = args.output or results / f'{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(
        json.dumps({'dataset': args.cases.name, 'judge_model': args.model, 'cases': rows},
                   indent=2, allow_nan=False) + '\n',
        encoding='utf-8',
    )
    print(f'Results written to {output}')
    return int(any(row['errors'] for row in rows))


if __name__ == '__main__':
    raise SystemExit(main())
