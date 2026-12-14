"""Build a small, query-focused evidence packet for local model prompts."""
import re

STOPWORDS = {'what', 'whats', 'with', 'from', 'this', 'that', 'about', 'latest',
             'the', 'and', 'for', 'into', 'difference', 'between', 'pros', 'cons'}
REQUEST_WORDS = {'deep', 'depth', 'research', 'explain', 'provide', 'detail', 'detailed',
                 'please', 'overview', 'investigate', 'comprehensive', 'tell', 'study',
                 'recent', 'recently', 'changes', 'changed', 'history', 'civilization',
                 'civilisation', 'compare', 'sources', 'source', 'years', 'over'}


def terms(text: str) -> set[str]:
    return set(re.findall(r'[a-z0-9]{3,}', text.casefold())) - STOPWORDS


def select_sources(query: str, sources: list[dict], tasks: list[str] | None = None,
                   max_sources: int = 6, snippet_chars: int = 450) -> list[dict]:
    """Reserve evidence for each plan task before filling remaining slots by relevance."""
    unique = list({source.get('url'): source for source in sources if source.get('url')}.values())
    def subject_terms(text: str) -> set[str]:
        return { word for word in terms(text)} - REQUEST_WORDS  #'maya' if word == 'mayan' else

    subject = subject_terms(query)
    if subject:
        unique = [
            source for source in unique
            if subject & subject_terms(source.get('title', '') + ' ' + source['url'])
            or len(subject & subject_terms(source.get('snippet', ''))) >= 2
        ]
    substantive = [
        source for source in unique
        if not re.search(r'\b(?:table of contents|bibliographic record|collection directory)\b',
                         source.get('title', ''), re.I)
    ]
    if substantive:
        unique = substantive
    selected = []
    selected_urls = set()
<<<<<<< HEAD
    objectives = (tasks or [])[:3] or [query]
=======
    objectives = tasks or [query]
>>>>>>> master
    for objective in objectives:
        objective_terms = terms(objective) | terms(query)
        ranked = sorted(unique, key=lambda source: -len(
            objective_terms & terms(source.get('title', '') + ' ' + source.get('snippet', ''))))
        for source in ranked:
            if source['url'] not in selected_urls:
                selected.append(source)
                selected_urls.add(source['url'])
                break
    for source in sorted(unique, key=lambda source: -len(
            terms(query) & terms(source.get('title', '') + ' ' + source.get('snippet', '')))):
        if len(selected) >= max_sources:
            break
        if source['url'] not in selected_urls:
            selected.append(source)
            selected_urls.add(source['url'])
    return [{'title': source.get('title', ''), 'url': source['url'],
             'snippet': source.get('snippet', '')[:snippet_chars]} for source in selected[:max_sources]]
