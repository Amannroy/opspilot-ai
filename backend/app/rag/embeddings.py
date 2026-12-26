"""Text embeddings with FastEmbed (ONNX Runtime, CPU only, no PyTorch, no API key, free).

An embedding turns text into a list of numbers (a vector) so that texts with similar
meaning get nearby vectors. bge-small-en-v1.5 gives 384 numbers per text.

The model (~67 MB) is downloaded once from Hugging Face into EMBEDDING_CACHE_DIR and
then loaded from disk. Only runbook text and search queries are embedded locally;
nothing is sent to an external API.
"""

from collections.abc import Iterable
from threading import Lock
from typing import Protocol

from app.core.config import get_settings
from app.core.memory import release_free_memory


class Embedder(Protocol):
    dimensions: int

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedEmbedder:
    def __init__(self, model_name: str | None = None, cache_dir: str | None = None) -> None:
        settings = get_settings()
        self.model_name = model_name or settings.embedding_model
        self.cache_dir = cache_dir or settings.embedding_cache_dir
        self._model = None
        self._lock = Lock()
        self.dimensions = 384  # bge-small-en-v1.5; checked against the real output in load()

    def load(self) -> None:
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding  # imported lazily: keeps app start-up fast when RAG is unused

                self._model = TextEmbedding(model_name=self.model_name, cache_dir=self.cache_dir, threads=get_settings().embedding_threads)
                self.dimensions = len(next(iter(self._model.embed(["dimension check"]))))
                release_free_memory()  # model loading peaks ~80 MB above what it keeps using

    def _vectors(self, vectors: Iterable) -> list[list[float]]:
        return [vector.tolist() for vector in vectors]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        self.load()
        return self._vectors(self._model.passage_embed(texts))

    def embed_query(self, text: str) -> list[float]:
        self.load()
        return self._vectors(self._model.query_embed(text))[0]
