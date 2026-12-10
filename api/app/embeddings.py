"""Shared embedding logic.

Every path that writes or queries vectors (seed loader, API, Phase 5 pipeline)
must go through this module so documents and queries live in the same space.

Uses fastembed (ONNX Runtime) rather than sentence-transformers/PyTorch: same
model, ~10x smaller install and far less RAM, which matters on Render's
512 MB free instance.
"""

import os
from functools import lru_cache
from typing import Iterable, Sequence

import numpy as np

MODEL_NAME = "BAAI/bge-small-en-v1.5"
EMBEDDING_DIM = 384

# bge models expect this prefix on short *queries* (not on documents).
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding

    # FASTEMBED_CACHE_PATH lets the deploy build download the model once into the
    # app directory, so instances don't fetch it at startup.
    return TextEmbedding(MODEL_NAME, cache_dir=os.environ.get("FASTEMBED_CACHE_PATH"))


def _normalize(m: np.ndarray) -> np.ndarray:
    return m / np.clip(np.linalg.norm(m, axis=-1, keepdims=True), 1e-12, None)


def perfume_document(
    top: Sequence[str] = (),
    heart: Sequence[str] = (),
    base: Sequence[str] = (),
    accords: Sequence[str] = (),
) -> str:
    """Text that represents a perfume's scent for embedding.

    Name and brand are left out on purpose: we want neighbours that *smell*
    alike, not ones that share a brand or a word in the name.
    """
    parts = []
    if top:
        parts.append("Top notes: " + ", ".join(top) + ".")
    if heart:
        parts.append("Heart notes: " + ", ".join(heart) + ".")
    if base:
        parts.append("Base notes: " + ", ".join(base) + ".")
    if accords:
        parts.append("Accords: " + ", ".join(accords) + ".")
    return " ".join(parts)


def embed_documents(texts: Iterable[str], batch_size: int = 256) -> np.ndarray:
    vectors = np.array(list(_model().embed(list(texts), batch_size=batch_size)), dtype=np.float32)
    return _normalize(vectors)


def warm_up() -> None:
    _model()


def embed_query(text: str) -> np.ndarray:
    vector = np.array(next(iter(_model().embed([QUERY_PREFIX + text]))), dtype=np.float32)
    return _normalize(vector)
