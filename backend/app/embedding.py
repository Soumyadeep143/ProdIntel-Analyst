"""Which embedder produces the vectors, in one place.

The shipped embedder is a signed hashing of tokens: no dependency, no model, no memory, and
cosines that measure word overlap rather than meaning. It is the honest description of what the
current retrieval does, and it is what the eval harness measured at 0.47 recall on its own.

A real embedding model measures much better (bge-small-en-v1.5, vector-only: recall 0.93 against
0.47), but it costs about 240 MB of resident memory to load, which is a large share of a 512 MB
free instance. So the choice is a setting rather than a rewrite, the default does not move until
the app path reproduces the standalone measurement, and the state is visible in /api/system/info
instead of being something an operator has to infer.
"""

from __future__ import annotations

from array import array
from typing import Optional, Protocol

from app.store import embed as hashed_embed

HASHED_DIM = 256
BGE_MODEL = "BAAI/bge-small-en-v1.5"
BGE_DIM = 384


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, text: str) -> array: ...


class HashedEmbedder:
    """Signed hashing of tokens. No dependency, no model, no memory."""

    name = "hashed-tokens"
    dim = HASHED_DIM

    def embed(self, text: str) -> array:
        return hashed_embed(text)


class BgeEmbedder:
    """bge-small-en-v1.5 through fastembed. Imported lazily so a deployment that does not use it
    never pays the memory, and a deployment that asks for it without the dependency gets a clear
    error rather than an import crash at boot."""

    name = BGE_MODEL
    dim = BGE_DIM

    def __init__(self) -> None:
        self._model = None

    @staticmethod
    def available() -> bool:
        try:
            import fastembed  # noqa: F401
        except Exception:
            return False
        return True

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=BGE_MODEL)
        return self._model

    def embed(self, text: str) -> array:
        vector = [float(value) for value in next(iter(self._load().embed([text or ""])))]
        # The store scores with a dot product, which is only a cosine for unit vectors. fastembed
        # does not guarantee normalisation, so normalise here rather than assume it.
        norm = sum(value * value for value in vector) ** 0.5 or 1.0
        return array("f", [value / norm for value in vector])


def build_embedder(backend: str = "hashed") -> Embedder:
    if backend in ("hashed", "hash", ""):
        return HashedEmbedder()
    if backend == "bge":
        return BgeEmbedder()
    raise ValueError(f"Unknown embedding backend: {backend}")


def embedding_status(backend: str = "hashed") -> dict:
    """What the API is actually using, and whether the alternative is installed here."""
    embedder = build_embedder(backend)
    bge_available = BgeEmbedder.available()
    return {
        "backend": embedder.name,
        "dim": embedder.dim,
        "bge": {
            "model": BGE_MODEL,
            "dim": BGE_DIM,
            "installed": bge_available,
            "measured": {
                "vector_only_recall_k4": 0.93,
                "hashed_vector_only_recall_k4": 0.47,
                "resident_memory_mb": 240,
                "note": (
                    "Measured standalone with fastembed over the bundled 21-document corpus, "
                    "top 4, five gold cases. Resident memory is the load delta over a bare "
                    "Python process on a single-CPU sandbox, not a production figure."
                ),
            },
        },
    }
