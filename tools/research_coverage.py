"""Keep broad and multi-topic research tied to explicit coverage objectives."""
import re
from tools.evidence_selection import terms

<<<<<<< HEAD
=======
DEEP_REQUEST = re.compile(r'\b(?:in[- ]depth|in detail|detailed|comprehensive)\b', re.I)
MAX_RESEARCH_OBJECTIVES = 6


>>>>>>> master
def report_objectives(query: str, tasks: list[str]) -> list[str]:
    subjects = re.fullmatch(
        r'\s*explain\s+([\w.+#-]+)\s+and\s+([\w.+#-]+)\s+in\s+(?:detail|depth)[.!?]?\s*',
        query, re.I,
    )
    if subjects:
        return list(subjects.groups())
<<<<<<< HEAD
=======
    objectives = list(dict.fromkeys(task.strip() for task in tasks if task.strip()))
    if DEEP_REQUEST.search(query) and len(objectives) >= 4:
        return objectives[:MAX_RESEARCH_OBJECTIVES]
>>>>>>> master
    technical_subject = re.fullmatch(
        r'\s*(?:do\s+)?(?:a\s+)?technical\s+in[- ]depth\s+research\s+(?:about|on)\s+(.+?)[.!?]?\s*',
        query, re.I,
    )
    if technical_subject:
        subject = technical_subject[1]
        return [f'{subject} {aspect}' for aspect in (
            'architecture mechanisms planning tool execution',
<<<<<<< HEAD
            'implementation patterns state memory orchestration tradeoffs',
            'evaluation benchmarks reliability failure modes',
        )]
    return list(dict.fromkeys(task.strip() for task in tasks if task.strip()))[:3]
=======
            'implementation patterns state memory orchestration',
            'concrete examples and evaluation benchmarks',
            'tradeoffs reliability failure modes',
        )]
    if DEEP_REQUEST.search(query):
        return [f'{query.strip().rstrip("?.!")} — {aspect}' for aspect in (
            'core concepts and how they work',
            'main practical benefits and where they apply',
            'concrete examples and implementation patterns',
            'tradeoffs, constraints, and failure cases',
        )]
    return objectives[:3]
>>>>>>> master


def objective_sources(objective: str, sources: list[dict], search_results: list[dict],
                      common_terms: set[str] | None = None) -> list[dict]:
    """Prefer the worker's own results, with later relevant searches as backups."""
    words = terms(objective) - {
        'explain', 'research', 'investigate', 'technical', 'detail', 'overview', 'examples',
        'search', 'find', 'official', 'documentation', 'sources', 'understand', 'provide',
    }
    common = words & (common_terms or set())
    specific = words - common or words
    worker_urls = {
        source.get('url') for result in search_results
        if result.get('task', '').casefold() == objective.casefold()
        for source in result.get('sources', [])
    }

    def rank(source: dict) -> tuple[int, int, bool]:
        title = terms(source.get('title', ''))
        excerpt = terms(source.get('snippet', ''))
        vocabulary = title | excerpt
        if common and not common & vocabulary:
            return (0, 0, False)
        return (len(specific & vocabulary), len(specific & title), source.get('url') in worker_urls)

    candidates = sorted(sources, key=rank, reverse=True)
    return [source for source in candidates if rank(source)[0] and source.get('snippet', '').strip()][:3]
