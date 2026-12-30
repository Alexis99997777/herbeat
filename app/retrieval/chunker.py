"""Chunk clinical report bodies for retrieval.

Simple character-based windowing with sentence-boundary preference: aim for
~500 chars per chunk with 80 chars overlap, but prefer to break on the nearest
sentence end (. ! ? newline) within ±120 chars of the target boundary. This
keeps clinical narratives (which mix prose, labs, and bullet lists) readable
in the model's context without needing a full NLP pipeline."""
from __future__ import annotations

import re

_TARGET_CHARS = 500
_OVERLAP = 80
_BOUNDARY_WINDOW = 120
_SENTENCE_END = re.compile(r"[\.\!\?\n]")


def chunk(body: str) -> list[str]:
    body = (body or "").strip()
    if not body:
        return []
    if len(body) <= _TARGET_CHARS:
        return [body]

    out: list[str] = []
    i = 0
    n = len(body)
    while i < n:
        end = min(i + _TARGET_CHARS, n)
        # Prefer a sentence boundary within ±_BOUNDARY_WINDOW of `end`.
        if end < n:
            lo = max(i + _TARGET_CHARS - _BOUNDARY_WINDOW, i + 1)
            hi = min(i + _TARGET_CHARS + _BOUNDARY_WINDOW, n)
            window = body[lo:hi]
            matches = list(_SENTENCE_END.finditer(window))
            if matches:
                # Use the last boundary in the window — gives the longest readable unit.
                end = lo + matches[-1].end()
        piece = body[i:end].strip()
        if piece:
            out.append(piece)
        if end >= n:
            break
        i = max(end - _OVERLAP, i + 1)
    return out
