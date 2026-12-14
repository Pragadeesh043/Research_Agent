"""Detect drafts and findings that contain only citation markup."""

import re


def has_explanatory_text(text: str) -> bool:
    body = re.split(
        r'(?im)^[ \t]*(?:#{1,6}[ \t]+)?\**(?:sources?|references?|citations?)\**'
        r'[ \t]*:?[ \t]*\**[ \t]*$',
        text,
        maxsplit=1,
    )[0]
    body = re.sub(r'(?im)^[ \t]*\**evidence limits?[ \t]*:.*$', '', body)
    body = re.sub(r'(?m)^[ \t]*#{1,6}[ \t]+.*$', '', body)
    body = re.sub(r'\[[^\]\n]*\]\(<?https?://[^\s>)]+>?(?:[ \t]+"[^"]*")?\)', '', body)
    body = re.sub(r'https?://[^\s<>]+', '', body)
    body = re.sub(r'\[\s*[Ss]?\d+(?:\s*[,;–-]\s*[Ss]?\d+)*\s*\]', '', body)
    return any(character.isalpha() for character in body)
