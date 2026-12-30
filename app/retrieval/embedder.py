"""BGE-small-en-v1.5 wrapper (384-dim). Model is loaded lazily on first call
and kept as a module-level singleton so the FastAPI worker pays the load cost
once. CPU inference is ~5ms/chunk — good enough for ingestion and live search."""
from __future__ import annotations

import logging
import threading
from typing import Iterable

log = logging.getLogger("herbeat.retrieval.embedder")

_MODEL_NAME = "BAAI/bge-small-en-v1.5"
_DIM = 384
_model = None
_lock = threading.Lock()


def _get_model():
    global _model
    if _model is None:
        with _lock:
            if _model is None:
                from sentence_transformers import SentenceTransformer
                log.info("loading embedding model %s", _MODEL_NAME)
                _model = SentenceTransformer(_MODEL_NAME)
    return _model


def dim() -> int:
    return _DIM


def encode(texts: Iterable[str]) -> list[list[float]]:
    """Encode a batch of strings to L2-normalised 384-dim vectors.

    BGE expects a short task prefix for queries but not for passages — we only
    add the prefix in `encode_query` to keep ingestion plain."""
    m = _get_model()
    vecs = m.encode(list(texts), normalize_embeddings=True, show_progress_bar=False)
    return [list(map(float, v)) for v in vecs]


def encode_query(query: str) -> list[float]:
    """Encode a single query. BGE's official prefix for retrieval tasks."""
    prefixed = f"Represent this sentence for searching relevant passages: {query}"
    return encode([prefixed])[0]
