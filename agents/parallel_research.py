"""Parallel web research with one approval before fan-out."""
from langgraph.types import Send, interrupt
from tools.search_tool import search_web


def approve_research_plan(state: dict) -> dict:
    tasks = state.get('research_tasks', [])[:3]
    if not tasks:
        return {'approved_research_tasks': []}
    if state.get('web_approval') is False:
        return {'approved_research_tasks': []}
    decision = interrupt({'name': 'parallel_web_research', 'args': {'queries': tasks},
                          'purpose': 'Run these independent web searches in parallel.'})
    action = decision.get('action') if isinstance(decision, dict) else None
    if action == 'reject':
        return {'approved_research_tasks': [], 'web_approval': False}
    if action == 'edit':
        edited = decision.get('args', {}).get('queries', [])
        tasks = [query.strip() for query in edited[:3] if isinstance(query, str) and query.strip()] if isinstance(edited, list) else []
    if action not in ('approve', 'edit') or not tasks:
        return {'approved_research_tasks': [], 'web_approval': False}
    return {'approved_research_tasks': tasks, 'web_approval': True}


def dispatch_research(state: dict):
    tasks = state.get('approved_research_tasks', [])
    if not tasks:
        if state.get('web_approval') is False and not state.get('saved_reports') and not state.get('document_chunks'):
            return 'no_evidence'
        return 'researcher'
    return [Send('parallel_search', {'task': task}) for task in tasks]


def parallel_search(state: dict) -> dict:
    task = state['task']
    print(f'[PARALLEL RESEARCH] Searching: {task}', flush=True)
    try:
        sources = search_web(task, max_results=5)
        return {'parallel_results': [{'task': task, 'sources': sources, 'error': ''}]}
    except Exception as exc:
        return {'parallel_results': [{'task': task, 'sources': [], 'error': str(exc)}]}


def merge_research(state: dict) -> dict:
    sections = []
    sources = list(state.get('research_sources', []))
    seen = {item.get('url') for item in sources}
    for result in state.get('parallel_results', []):
        sections.append(f"Research question: {result['task']}")
        if result['error']:
            sections.append(f"Search failed: {result['error']}")
        for source in result['sources']:
            url = source.get('url', '')
            if url and url not in seen:
                seen.add(url)
                sources.append(source)
                sections.append(f"- {source.get('title', '')} ({url}): {source.get('snippet', '')[:300]}")
    notes = '\n'.join(sections)
    return {'research_sources': sources,
            'web_search_failed': any(result['error'] for result in state.get('parallel_results', [])),
            'research_notes': (state.get('research_notes', '') + '\n' + notes).strip()}
