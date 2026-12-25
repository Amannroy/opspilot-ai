"""RAG layer: chunking, repeatable ingestion, semantic search, data separation.

Uses the REAL FastEmbed model (downloaded once into backend/.cache/fastembed), so the
retrieval-quality assertions test actual embeddings, not a fake.
"""

import json
import pytest
from qdrant_client import QdrantClient

from app.fixtures import DATA_DIR, RUNBOOKS_DIR, SCENARIOS_DIR, list_runbooks, scenario_ids
from app.rag.chunking import MAX_CHUNK_CHARS, chunk_runbook
from app.rag.store import CORPUS, KnowledgeBase


def all_payloads(kb):
    points, _ = kb.client.scroll(kb.collection, limit=1000, with_payload=True)
    return [p.payload for p in points]


# ---------- Chunking ----------


def test_runbooks_are_split_into_section_chunks_with_stable_ids():
    runbook = list_runbooks()[0]
    chunks = chunk_runbook(runbook)
    assert [c.chunk_id for c in chunks] == [f"{runbook.id}#{i}" for i in range(1, len(chunks) + 1)]
    assert chunks == chunk_runbook(runbook)  # deterministic
    assert all(c.text.startswith(f"{runbook.id} {runbook.title} - {c.section}\n") for c in chunks)
    assert {"Symptoms", "Common causes", "Diagnosis steps"} <= {c.section for c in chunks}
    assert not any("Fictional ShopKart runbook" in c.text for c in chunks)  # note is metadata, not content


def test_long_sections_are_split_below_the_size_limit():
    runbook = list_runbooks()[0]
    long_body = "## Huge section\n" + "\n".join(f"- step {i}: " + "check the pool metrics carefully " * 3 for i in range(80))
    chunks = chunk_runbook(runbook.model_copy(update={"content": long_body}))
    assert len(chunks) > 1
    header = len(f"{runbook.id} {runbook.title} - Huge section\n")
    assert all(len(c.text) <= MAX_CHUNK_CHARS + header for c in chunks)
    assert "step 79" in chunks[-1].text


def test_every_runbook_produces_chunks_and_ids_are_unique():
    chunks = [c for r in list_runbooks() for c in chunk_runbook(r)]
    assert {c.runbook_id for c in chunks} == {r.id for r in list_runbooks()}
    assert len({c.chunk_id for c in chunks}) == len(chunks)


# ---------- Ingestion ----------


def test_ingestion_is_repeatable_without_duplicates(embedder):
    base = KnowledgeBase(QdrantClient(location=":memory:"), embedder)
    first = base.ingest()
    second = base.ingest()
    expected = sum(len(chunk_runbook(r)) for r in list_runbooks())
    assert (first.added, first.total) == (expected, expected)
    assert (second.added, second.updated, second.unchanged, second.removed, second.total) == (0, 0, expected, 0, expected)


def test_changed_chunks_are_re_embedded_and_removed_chunks_deleted(embedder):
    base = KnowledgeBase(QdrantClient(location=":memory:"), embedder)
    runbooks = list_runbooks()
    base.ingest(runbooks)
    total = base.count()

    edited = runbooks[0].model_copy(update={"content": runbooks[0].content.replace("Symptoms", "Signs", 1)})
    report = base.ingest([edited, *runbooks[1:]])
    assert report.updated == 1 and report.added == 0 and report.total == total

    report = base.ingest(runbooks[1:])  # RB-001 deleted from the corpus
    assert report.removed == len(chunk_runbook(runbooks[0]))
    assert all(p["runbook_id"] != runbooks[0].id for p in all_payloads(base))


def test_persistent_index_survives_reopen_without_duplicates(embedder, tmp_path):
    client = QdrantClient(path=str(tmp_path / "qdrant"))
    KnowledgeBase(client, embedder).ingest()
    client.close()
    reopened = KnowledgeBase(QdrantClient(path=str(tmp_path / "qdrant")), embedder)
    report = reopened.ingest()
    assert report.added == 0 and report.unchanged == report.total
    reopened.client.close()


def test_duplicate_runbook_ids_are_rejected(embedder):
    runbook = list_runbooks()[0]
    with pytest.raises(ValueError, match="Duplicate chunk IDs"):
        KnowledgeBase(QdrantClient(location=":memory:"), embedder).ingest([runbook, runbook])


# ---------- Data separation ----------


def test_only_fictional_runbooks_are_indexed_and_labelled(kb):
    payloads = all_payloads(kb)
    runbook_files = {p.name for p in RUNBOOKS_DIR.glob("*.md")}
    assert payloads and {p["source_file"] for p in payloads} == runbook_files
    assert all(p["data_source"] == "simulated" and p["corpus"] == CORPUS for p in payloads)


@pytest.mark.parametrize("scenario_id", scenario_ids())
def test_answer_keys_are_never_indexed(kb, scenario_id):
    expected = json.loads((SCENARIOS_DIR / scenario_id / "expected.json").read_text(encoding="utf-8"))
    indexed = "\n".join(p["text"] for p in all_payloads(kb))
    assert "EVALUATION GROUND TRUTH" not in indexed
    if expected["likely_cause"]:
        assert expected["likely_cause"] not in indexed
    assert not any("expected.json" in p["source_file"] for p in all_payloads(kb))


def test_evaluation_fixtures_are_not_in_the_runbook_corpus(kb):
    assert not any(p["runbook_id"].startswith("RB-9") for p in all_payloads(kb))
    assert not list(RUNBOOKS_DIR.glob("RB-9*"))
    assert (DATA_DIR / "evaluation" / "rag_injection").is_dir()


def test_searching_never_writes_the_query_to_the_index(kb):
    before = kb.count()
    kb.search("My company's private incident: prod-db-7 password is hunter2")
    assert kb.count() == before


# ---------- Semantic search ----------

QUERIES = {
    "payment-db-pool-exhaustion": "Payment API timing out; QueuePool limit of size 20 overflow 0 reached; checkout failing",
    "auth-jwt-key-mismatch": "Users get 401 after login; JWT validation failed, kid not found in cached JWKS",
    "catalog-slow-query": "Product category pages are slow; sequential scan on the products table after a migration",
    "unknown-500-error": "Intermittent HTTP 500 'Something went wrong' on order details, no clear error in logs",
}


@pytest.mark.parametrize("scenario_id", sorted(QUERIES))
def test_top_result_comes_from_the_relevant_runbook(kb, scenario_id):
    expected = json.loads((SCENARIOS_DIR / scenario_id / "expected.json").read_text(encoding="utf-8"))
    results = kb.search(QUERIES[scenario_id])
    assert results, "relevant query returned nothing above the similarity threshold"
    assert results[0].runbook_id in expected["relevant_runbooks"]
    assert [r.score for r in results] == sorted((r.score for r in results), reverse=True)


@pytest.mark.parametrize(
    "query",
    ["How do I bake sourdough bread at home?", "Kubernetes pod evicted due to disk pressure", "Marketing email unsubscribe link broken"],
)
def test_unrelated_queries_return_nothing_above_the_threshold(kb, query):
    assert kb.search(query) == []


def test_empty_query_returns_nothing(kb):
    assert kb.search("   ") == []


def test_top_k_is_respected(kb):
    assert len(kb.search(QUERIES["auth-jwt-key-mismatch"], top_k=2)) == 2


def test_search_with_context_adds_the_rest_of_the_best_runbook(kb):
    query = QUERIES["payment-db-pool-exhaustion"]
    hits = kb.search(query)
    expanded = kb.search_with_context(query)
    assert expanded[: len(hits)] == hits  # top-k first, unchanged
    best = hits[0].runbook_id
    best_ids = {c.chunk_id for c in expanded if c.runbook_id == best}
    assert best_ids == {f"{best}#{i}" for i in range(1, len(best_ids) + 1)}  # every section of the best runbook
    assert any(c.section.startswith("Mitigation") for c in expanded if c.runbook_id == best)
    assert len({c.chunk_id for c in expanded}) == len(expanded)  # no duplicates


def test_search_with_context_is_empty_for_unrelated_queries(kb):
    assert kb.search_with_context("How do I bake sourdough bread at home?") == []
