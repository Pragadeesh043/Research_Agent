"""Format reviewed answers and resolve their source references."""
import re
from urllib.parse import urlsplit

from langchain_core.runnables import RunnableConfig

from state import ResearchState
from agents.supervisor_agent import needs_current_evidence


def polisher_agent(state: ResearchState, config: RunnableConfig) -> dict:
    notice = ''
    if state.get('approval_status') == 'expired':
        notice = 'Web approval expired. This response uses only information available without that search.'
        if needs_current_evidence(state.get('query', '')):
            notice += ' Current details could not be verified.'
        notice += '\n\n'
    if not state.get('is_approved'):
        excerpts = []
        for item in state.get('draft_sources', []):
            url = item.get('url', '')
            snippet = ' '.join(item.get('snippet', '').split())
            if urlsplit(url).scheme not in ('http', 'https') or not snippet:
                continue
            title = ' '.join(item.get('title', '').split()) or 'Retrieved source'
            title = re.sub(r'([\\\[\]<>])', r'\\\1', title)
            safe_url = url.replace('<', '%3C').replace('>', '%3E').replace(' ', '%20')
            if len(snippet) > 360:
                snippet = snippet[:360].rsplit(' ', 1)[0] + '…'
            snippet = re.sub(r'([\\\[\]<>#*_\x60~])', r'\\\1', snippet)
            excerpts.append(f'- [{title}](<{safe_url}>)\n  > {snippet}')
            if len(excerpts) == 3:
                break
        if excerpts:
            return {'final_output': (
                notice + 'I couldn’t verify a complete answer. The available evidence didn’t support '
                'a full response at the requested depth. These relevant source excerpts cover '
                'only part of your question.\n\n' + '\n\n'.join(excerpts)
            )}
        return {'final_output': (
            notice + 'I couldn’t verify an answer. I don’t have enough relevant, reliable evidence '
            'to cover the request at the requested depth.'
        )}
    sources = state.get('draft_sources', [])

    def render(match: re.Match) -> str:
        index = int(match[1]) - 1
        if not 0 <= index < len(sources):
            return match[0]
        url = sources[index]['url'].replace('<', '%3C').replace('>', '%3E')
        return f'[{index + 1}](<{url}>)'

    answer = re.sub(r'\[S(\d+)\]', render, state['draft']).strip()
    filenames = dict.fromkeys(re.findall(r'^Document: (.+) \(chunk \d+\)$',
                                         state.get('document_notes', ''), re.M))
    if filenames and not any(name in answer for name in filenames):
        answer += '\n\nDocument sources: ' + ', '.join(filenames)
    return {'final_output': notice + answer}
