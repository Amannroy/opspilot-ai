"""The knowledge base: runbook chunks stored as vectors in embedded Qdrant.

"Embedded" means Qdrant runs inside our Python process (local mode): no separate server,
no account, nothing to pay for. With QDRANT_PATH=":memory:" the index lives in RAM and is
rebuilt from the five runbooks at start-up, which takes about a second.

What is indexed: ONLY the fictional ShopKart runbooks from data/runbooks/. Scenario
answer keys (expected.json), scenario logs and user incidents are never written here;
user text is only used as a search query.

Repeatable ingestion: each chunk gets a deterministic point ID (UUID5 of "RB-001#2"), so
re-ingesting overwrites instead of duplicating. Unchanged chunks (same content hash) are
skipped, changed ones are re-embedded, and chunks that no longer exist are deleted.
"""

import uuid
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock

from qdrant_client import QdrantClient, models

from app.core.config import get_settings
from app.fixtures import Runbook, list_runbooks
from app.rag.chunking import Chunk, chunk_runbook
from app.rag.embeddings import Embedder, FastEmbedEmbedder

COLLECTION = "shopkart_runbooks"
CORPUS = "shopkart-runbooks"
_ID_NAMESPACE = uuid.UUID("6f1c0a2e-4b7d-4e57-9a51-0b3c5d2e8f10")


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(_ID_NAMESPACE, chunk_id))


@dataclass(frozen=True)
class IngestReport:
    added: int
    updated: int
    unchanged: int
    removed: int
    total: int


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    runbook_id: str
    title: str
    section: str
    text: str
    source_file: str
    score: float  # cosine similarity, roughly 0..1 here; higher = more similar
    data_source: str  # always "simulated": fictional ShopKart documentation


class KnowledgeBase:
    def __init__(self, client: QdrantClient, embedder: Embedder, collection: str = COLLECTION) -> None:
        self.client = client
        self.embedder = embedder
        self.collection = collection
        self._lock = Lock()  # local-mode Qdrant is not designed for concurrent writers

    def _ensure_collection(self) -> None:
        if not self.client.collection_exists(self.collection):
            self.client.create_collection(
                self.collection,
                vectors_config=models.VectorParams(size=self.embedder.dimensions, distance=models.Distance.COSINE),
            )

    def _existing_hashes(self) -> dict[str, str]:
        hashes: dict[str, str] = {}
        offset = None
        while True:
            points, offset = self.client.scroll(self.collection, limit=256, offset=offset, with_payload=["content_hash"])
            hashes.update({str(p.id): p.payload["content_hash"] for p in points})
            if offset is None:
                return hashes

    def ingest(self, runbooks: list[Runbook] | None = None) -> IngestReport:
        runbooks = list_runbooks() if runbooks is None else runbooks
        chunks: list[Chunk] = [chunk for runbook in runbooks for chunk in chunk_runbook(runbook)]
        with self._lock:
            if hasattr(self.embedder, "load"):
                self.embedder.load()  # so the vector size is known before the collection is created
            self._ensure_collection()
            existing = self._existing_hashes()
            wanted = {point_id(c.chunk_id): c for c in chunks}
            if len(wanted) != len(chunks):
                raise ValueError("Duplicate chunk IDs: runbook IDs must be unique")

            to_embed = [c for pid, c in wanted.items() if existing.get(pid) != c.content_hash]
            if to_embed:
                vectors = self.embedder.embed_passages([c.text for c in to_embed])
                self.client.upsert(
                    self.collection,
                    points=[
                        models.PointStruct(id=point_id(c.chunk_id), vector=v, payload=self._payload(c))
                        for c, v in zip(to_embed, vectors, strict=True)
                    ],
                )
            stale = [pid for pid in existing if pid not in wanted]
            if stale:
                self.client.delete(self.collection, points_selector=models.PointIdsList(points=stale))

            updated = sum(1 for c in to_embed if point_id(c.chunk_id) in existing)
            return IngestReport(
                added=len(to_embed) - updated,
                updated=updated,
                unchanged=len(chunks) - len(to_embed),
                removed=len(stale),
                total=self.count(),
            )

    @staticmethod
    def _payload(chunk: Chunk) -> dict:
        return {
            "chunk_id": chunk.chunk_id,
            "runbook_id": chunk.runbook_id,
            "title": chunk.title,
            "section": chunk.section,
            "text": chunk.text,
            "source_file": chunk.source_file,
            "content_hash": chunk.content_hash,
            "corpus": CORPUS,
            "data_source": "simulated",
        }

    def count(self) -> int:
        if not self.client.collection_exists(self.collection):
            return 0
        return self.client.count(self.collection, exact=True).count

    def search_with_context(self, query: str) -> list[RetrievedChunk]:
        """Top-k search, plus the remaining sections of the best-matching runbook.

        Small-chunk retrieval can miss a key section of the right runbook (for example the
        "Mitigation" caveat "increasing pool size only delays exhaustion"). Our runbooks are
        short (~600 tokens), so the whole best runbook is added as context, best scores first.
        """
        settings = get_settings()
        if not query.strip() or self.count() == 0:
            return []
        vector = self.embedder.embed_query(query)  # embed once, use for both searches
        hits = self._query(vector, limit=settings.rag_top_k, min_score=settings.rag_min_score)
        if not hits:
            return []
        have = {h.chunk_id for h in hits}
        same_runbook = self._query(
            vector, limit=64, min_score=-1.0,
            query_filter=models.Filter(must=[models.FieldCondition(key="runbook_id", match=models.MatchValue(value=hits[0].runbook_id))]),
        )
        return hits + [c for c in same_runbook if c.chunk_id not in have]

    def search(self, query: str, top_k: int | None = None, min_score: float | None = None) -> list[RetrievedChunk]:
        """Semantic search: the closest chunks to the query with score >= min_score (best first)."""
        settings = get_settings()
        top_k = settings.rag_top_k if top_k is None else top_k
        min_score = settings.rag_min_score if min_score is None else min_score
        if not query.strip() or self.count() == 0:
            return []
        return self._query(self.embedder.embed_query(query), limit=top_k, min_score=min_score)

    def _query(
        self, vector: list[float], limit: int, min_score: float, query_filter: models.Filter | None = None
    ) -> list[RetrievedChunk]:
        result = self.client.query_points(
            self.collection,
            query=vector,
            query_filter=query_filter,
            limit=limit,
            score_threshold=min_score,
            with_payload=True,
        )
        return [
            RetrievedChunk(
                chunk_id=p.payload["chunk_id"],
                runbook_id=p.payload["runbook_id"],
                title=p.payload["title"],
                section=p.payload["section"],
                text=p.payload["text"],
                source_file=p.payload["source_file"],
                score=round(p.score, 4),
                data_source=p.payload["data_source"],
            )
            for p in result.points
        ]


@lru_cache
def get_knowledge_base() -> KnowledgeBase:
    """The shared knowledge base, built once per process from the runbooks on disk."""
    settings = get_settings()
    client = QdrantClient(location=":memory:") if settings.qdrant_path == ":memory:" else QdrantClient(path=settings.qdrant_path)
    kb = KnowledgeBase(client, FastEmbedEmbedder())
    kb.ingest()
    return kb
