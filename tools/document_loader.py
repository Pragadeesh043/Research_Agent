"""Read user-selected local text documents without model-controlled paths."""
from pathlib import Path
import re
from math import ceil

MAX_DOCUMENT_BYTES = 10_000_000
CHUNK_CHARS = 1800
MAX_SELECTED_CHUNKS = 8
SUPPORTED = {'.txt', '.md'}


def load_documents(paths: list[str]) -> list[dict[str, str | int]]:
    """Load all text as bounded chunks; no beginning-only truncation."""
    sections = []
    for raw_path in paths[:5]:
        path = Path(raw_path).resolve(strict=True)
        if not path.is_file() or path.suffix.lower() not in SUPPORTED:
            raise ValueError(f'Unsupported document: {path}')
        if path.stat().st_size > MAX_DOCUMENT_BYTES:
            raise ValueError(f'Document exceeds 10 MB: {path}')
        content = path.read_text(encoding='utf-8-sig')
        sections.extend(_chunk_text(path.name, content))
    return sections


def load_uploaded_documents(files: list[tuple[str, bytes]]) -> list[dict[str, str | int]]:
    """Accept up to five UTF-8 text or Markdown uploads."""
    if len(files) > 5:
        raise ValueError('Upload at most five documents.')
    sections = []
    for name, data in files:
        safe_name = Path(name).name
        if Path(safe_name).suffix.lower() not in SUPPORTED or len(data) > MAX_DOCUMENT_BYTES:
            raise ValueError(f'Unsupported or oversized document: {safe_name}')
        try:
            content = data.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError(f'{safe_name} must be UTF-8 text.') from exc
        if not content.strip():
            raise ValueError(f'{safe_name} is empty.')
        sections.extend(_chunk_text(safe_name, content))
    return sections


def _chunk_text(name: str, content: str) -> list[dict[str, str | int]]:
    return [{'source': name, 'chunk': offset // CHUNK_CHARS + 1,
             'text': content[offset:offset + CHUNK_CHARS]}
            for offset in range(0, len(content), CHUNK_CHARS)]


def select_document_evidence(query: str, chunks: list[dict], limit: int = MAX_SELECTED_CHUNKS) -> str:
    """Pick relevant excerpts from anywhere in the uploaded documents."""
    terms = set(re.findall(r'[a-z0-9]{3,}', query.casefold()))
    terms -= {'the', 'and', 'what', 'with', 'from', 'this', 'that', 'about', 'please',
<<<<<<< HEAD
              'using', 'attached', 'handbook', 'document', 'only', 'explain', 'fastapi',
=======
              'using', 'attached', 'handbook', 'document', 'only', 'explain',
>>>>>>> master
              'for', 'are', 'was', 'were', 'does', 'which', 'would', 'tell', 'give'}
    if summary_requested(query):
        sections = []
        by_file: dict[str, list[str]] = {}
        for chunk in chunks:
            by_file.setdefault(chunk['source'], []).append(chunk['text'])
        for filename, parts in by_file.items():
            content = ''.join(parts)
            headings = list(re.finditer(r'^##[ \t]+(.+)$', content, re.M))
            for index, heading in enumerate(headings):
                end = headings[index + 1].start() if index + 1 < len(headings) else len(content)
                chunk_number = heading.start() // CHUNK_CHARS + 1
                sections.append((filename, chunk_number, heading[1], content[heading.end():min(end, heading.end() + 500)].strip()))
        if sections:
            count = min(28, len(sections))
            chosen_sections = [sections[i * (len(sections) - 1) // max(1, count - 1)] for i in range(count)]
            return '\n\n'.join(
                f'Document: {filename} (chunk {number})\n{heading[:120]}\n{excerpt[:260]}'
                for filename, number, heading, excerpt in chosen_sections
            )
        count = min(limit, len(chunks))
        chosen = [chunks[i * (len(chunks) - 1) // max(1, count - 1)] for i in range(count)]
        return '\n\n'.join(format_excerpt(chunk, 700) for chunk in chosen)
    ranked = []
    for chunk in chunks:
        words = re.findall(r'[a-z0-9]{3,}', chunk['text'].casefold())
        hits = terms.intersection(words)
        if len(hits) >= ceil(len(terms) * 0.6) and hits:
            ranked.append((len(hits), chunk))
    ranked.sort(key=lambda item: -item[0])
    return '\n\n'.join(
        format_excerpt(chunk, CHUNK_CHARS) for _, chunk in ranked[:min(limit, 4)]
    )


def summary_requested(query: str) -> bool:
    return bool(re.search(r'\b(summarize|summarise|summary|overview)\b', query, re.I)
                and not re.search(r'\b(section|chapter)\b', query, re.I))


def format_excerpt(chunk: dict, size: int) -> str:
    return f"Document: {chunk['source']} (chunk {chunk['chunk']})\n{chunk['text'][:size]}"
