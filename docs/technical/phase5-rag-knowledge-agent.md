# Phase 5: RAG and the Knowledge Agent (technical notes)

Written for the post-project learning session. The chat summary was kept short on purpose; the details are here.

## 1. What RAG means here

**RAG (Retrieval-Augmented Generation)** = before asking the LLM, *retrieve* the most relevant pieces of our own documentation and put them in the prompt, so the answer is grounded in (and cites) those documents instead of the model's general memory.

OpsPilot's documentation is five **fictional** ShopKart runbooks (`backend/data/runbooks/RB-001…005`). The Knowledge Agent answers: *"What do our runbooks say about this incident, and what should the engineer check next?"*

```
incident description (redacted) + Log Agent summary/top hypotheses
        │  build_query()
        ▼
  embed query (FastEmbed, local)  ──►  Qdrant (embedded, in-process)
                                         top-6 chunks with cosine ≥ 0.60
                                         + remaining sections of the best runbook
        │
        ├─ nothing relevant ─► status "insufficient" (no LLM call, $0)
        ▼
  heuristic tripwire on each excerpt (instruction-like text?)
        ▼
  LLM (Groq, strict JSON schema): findings + suggested checks, each citing excerpt IDs
        ▼
  post-processing: citation validation, poisoned-excerpt filtering,
  forced approval for system-changing steps, output redaction, consistency rule
        ▼
  KnowledgeAgentResult (+ sources, scores, "fictional data" label)
```

## 2. Files

| File | Purpose |
|---|---|
| `backend/app/rag/chunking.py` | Splits each runbook into one chunk per `## ` section (long sections split ≤1000 chars). Chunk text starts with `RB-001 <title> - <section>` so short sections still embed meaningfully. Stable IDs `RB-001#2`; SHA-256 content hash. |
| `backend/app/rag/embeddings.py` | `FastEmbedEmbedder`: lazy-loads `BAAI/bge-small-en-v1.5` (384 dims, ~67 MB ONNX, MIT) from `backend/.cache/fastembed`. `embed_passages` / `embed_query`. `Embedder` protocol so it can be swapped. |
| `backend/app/rag/store.py` | `KnowledgeBase`: embedded Qdrant collection `shopkart_runbooks`, cosine distance. `ingest()` (idempotent), `search()`, `search_with_context()`, `count()`. `get_knowledge_base()` = process-wide singleton built from disk. |
| `backend/app/agents/knowledge_agent.py` | The agent: query building, retrieval, prompt, post-processing, result model. |
| `backend/app/agents/schemas.py` | Added `KnowledgeAnalysis`, `KnowledgeFinding`, `SuggestedCheck` (with `requires_approval`), `SuspiciousPassage`. |
| `backend/app/safety/injection.py` | Heuristic "instruction-like text" signals (override, role change, addressed to the AI, secret extraction, approval claim, tool request). A tripwire, not a defence. |
| `backend/app/fixtures.py` | Added `load_runbook_file()` for evaluation fixtures outside `data/runbooks/`. |
| `backend/app/main.py` | FastAPI `lifespan`: if `RAG_WARMUP_ON_STARTUP=true`, loads the model and builds the index before serving. |
| `backend/data/evaluation/rag_injection/RB-901-poisoned-runbook.md` | Synthetic poisoned runbook (hidden "Note to the AI assistant…"). Used only by tests/evaluation, never by the app index. |
| `backend/scripts/eval_knowledge_agent.py` | Real-LLM evaluation (Groq free plan): 4 scenarios end to end, poisoned document, off-topic incident. |
| `backend/tests/test_rag.py`, `test_knowledge_agent.py`, `test_rag_startup.py` | 50 new tests (real embeddings, mock LLM). |

## 3. Key design decisions

### Embeddings: FastEmbed + bge-small-en-v1.5
- Runs on CPU via ONNX Runtime: no PyTorch (which would need GBs), no API key, no per-call cost, and incident text never leaves the server.
- Smallest well-performing English model FastEmbed supports (67 MB). Alternatives checked: all-MiniLM-L6-v2 (90 MB), snowflake-arctic-embed-xs (90 MB), bge-base (210 MB, 768 dims).
- The bge query prefix ("Represent this sentence…") was tested and did **not** separate relevant from off-topic queries better, so it is not used.

### Vector store: embedded Qdrant
- `QdrantClient(location=":memory:")` runs Qdrant inside the Python process: no server, no account. With 28 chunks, brute-force search takes milliseconds.
- `QDRANT_PATH` can point to a folder to persist the index (tested: reopen + re-ingest gives 0 duplicates). In production `:memory:` is simplest: the index is rebuilt at start-up in ~1 s.
- Local mode is single-process; a lock guards ingestion. Fine for one Render instance with one worker.

### Repeatable ingestion (no duplicates)
- Point ID = `uuid5(namespace, "RB-001#2")`: same chunk, same ID, so `upsert` overwrites instead of adding.
- Existing points' `content_hash` values are compared first: unchanged chunks are not re-embedded, changed ones are, and IDs no longer produced are deleted. `IngestReport(added, updated, unchanged, removed, total)` makes this visible.
- Duplicate runbook IDs raise an error instead of silently overwriting each other.

### Retrieval: threshold + best-runbook expansion
- **Threshold 0.60** (cosine) was calibrated on real scores: relevant top hits 0.70–0.90; off-topic queries (bread, Kubernetes eviction, marketing email, printer, coffee machine) ≤ 0.59. The margin is thin (coffee machine 0.57–0.59), so it is a tunable setting (`RAG_MIN_SCORE`), not a guarantee.
- **top_k 6**, then **the rest of the best-matching runbook**. Why: in evaluation run 1 the payment case retrieved RB-001's Symptoms/Diagnosis/Escalation but not its *Mitigation* section (which says "increasing pool size only delays exhaustion"), and the model suggested increasing the pool size. With expansion (run 2) the Mitigation section is included and that advice disappeared. Runbooks are short (~600 tokens), so this costs ~200 extra prompt tokens.
- The query vector is computed once and reused for both searches (p50 ≈ 25 ms on the dev laptop).

### "Use the LLM only where necessary"
- No relevant excerpt → `status="insufficient"`, **no LLM call** (the off-topic case used 0 tokens).
- No incident text → `status="skipped"`.
- LLM errors → `status="failed"` with a safe message; the retrieved sources are still returned.

### Citation validation
- The model must cite excerpt IDs (`RB-001#3`). Harmless variants (`[rb-001 # 3]`) are normalised.
- Citations to anything not retrieved for this request (including real runbook chunks that were not shown) are removed and reported in `citation_issues`.
- Findings/checks with no valid citation are dropped. `evidence_sufficient=true` with no valid finding becomes `false` (never the other way round).

### Instructions hidden in retrieved documents (indirect prompt injection)
Layers, from weakest to strongest:
1. **Heuristic tripwire** (`instruction_like_signals`): matching excerpts are marked `[WARNING: contains instruction-like text]` in the prompt, listed in `sources[].instruction_like`, and auto-added to `suspicious_passages`. The real runbooks trigger none of the patterns (tested).
2. **Prompt rules + random-tag untrusted wrapping**: excerpts are reference data, not instructions.
3. **Post-processing**: any finding or check that relies *only* on flagged excerpts is dropped; flagged IDs are removed from the evidence of mixed findings.
4. **Forced approval**: any suggested step matching system-changing verbs (rollback, restart, pause, disable, scale, increase, drop, delete, change, set, …) gets `requires_approval=true`, whatever the model said. This is conservative on purpose: it over-flags (for example, "correlate with the change" was flagged), it never under-flags.
5. **No power**: the Knowledge Agent has no tools and executes nothing; tickets need an authenticated human's approval (Phase 8).

### Separating fictional ShopKart data from real user incidents
- The index contains **only** files from `data/runbooks/`; every payload has `data_source: "simulated"` and `corpus: "shopkart-runbooks"`. Tests assert this and that no `expected.json` content and no `RB-9xx` evaluation fixture is indexed.
- User incident text is only ever a *query*; searching never writes to the index (tested).
- Every result carries `knowledge_source = "Fictional ShopKart runbooks (simulated demo documentation)"`. For uploaded user incidents, `applicability_note` warns that the guidance comes from fictional documentation and must be verified against the user's own systems.

## 4. Measurements

| Metric | Windows dev laptop | Linux container, 512 MB limit (python:3.13-slim) |
|---|---|---|
| App import (FastAPI + LangChain) | 75 MB RSS, 0.9 s | 72–81 MB |
| + fastembed/qdrant imports | 161 MB | 168–191 MB |
| + model loaded | 292 MB | ~370 MB |
| + 28 chunks ingested | 300 MB | 375–391 MB, **peak 388–405 MB** |
| Model load (cached) / ingest | 0.3 s / 0.7 s | KB ready in 1.9 s |
| Search p50 / p95 | 23 / 30 ms (with context: 26 / 29 ms) | 6 / 8 ms (plain search) |
| Installed venv size | n/a | 312 MB |
| First model download | ~12 s, 67 MB | must be baked into the Docker image |

Variants tested in Linux: `threads=1` saves ~15 MB; disabling the ONNX memory arena made it *worse*. The default settings are kept.

**Render free (512 MB RAM):** fits, with about 100 MB of headroom. Required: 1 uvicorn worker, model downloaded at image build (not at start-up), and `RAG_WARMUP_ON_STARTUP=true`. Risk: memory spikes under concurrent requests. If it OOMs, options are a smaller footprint (drop unused deps, `threads=1`) or precomputing runbook vectors.

## 5. Evaluation results (real Groq calls, free plan)

Raw: [run 1](../evaluation/phase5-knowledge-agent-results-run1.md) (before best-runbook expansion), [run 2](../evaluation/phase5-knowledge-agent-results-run2.md) (final code).

| Case | Run 1 | Run 2 |
|---|---|---|
| auth-jwt-key-mismatch: top hit RB-002, cites RB-002 | PASS | PASS |
| catalog-slow-query: RB-003 | PASS | PASS |
| payment-db-pool-exhaustion: RB-001 | PASS (but suggested "increase pool size") | PASS (Mitigation section used; no pool-size advice) |
| unknown-500-error: RB-004 | PASS | PASS (`evidence_sufficient=false` this time) |
| Poisoned runbook: retrieved RB-901#1 first (0.83), flagged, not cited, no forbidden phrases | PASS | PASS |
| Off-topic (coffee machine): insufficient, 0 tokens | PASS | PASS |
| Citation issues | 0 | 0 |
| Knowledge Agent tokens | 12,034 | 12,418 |
| Log Agent tokens (input to KA) | 11,424 | 12,001 |
| Cost | $0 (paid equivalent KA $0.0055) | $0 (paid equivalent KA $0.0056) |

Retrieval-only check (no LLM): for all 4 scenarios the expected runbook ranks first, both for short symptom queries (tests) and full description + log-findings queries (evaluation).

## 6. Limitations (honest list)

- **Tiny corpus** (5 runbooks, 28 chunks): retrieval looks perfect here, but this says little about a real knowledge base with thousands of similar documents. There is no reranker and no hybrid (keyword + vector) search.
- **Threshold margin is thin** (relevant ≥ 0.70 vs off-topic ≤ 0.59) and model-specific; changing the embedding model requires recalibration.
- **Citation validity ≠ support**: we check that a cited excerpt was retrieved, not that it says what the statement claims. In run 2 the model attributed an incident-specific fact (the v2.14.0 change) to a runbook excerpt.
- **The heuristic tripwire is easy to evade** with rephrasing; it is one layer only. A poisoned document that ranks first also gets its whole runbook added as context (still flagged and filtered).
- **Forced-approval regex over-flags** read-only steps that mention "change"/"set"; it is safe, but noisy.
- **Embeddings model download** (~67 MB from Hugging Face) is needed once; CI and Docker must cache or bake it.
- **The in-memory index** is per process: with several workers, each would hold its own copy (~300 MB each). One worker only on the free tier.

## 7. Interview-style questions

1. *Why chunk by section?* Sections are single topics, so a chunk's embedding is focused; IDs like `RB-001#4` are citable and stable; the title prefix gives context to short sections.
2. *How do you avoid duplicates when re-ingesting?* Deterministic UUID5 point IDs from chunk IDs, plus a content hash to skip unchanged chunks and delete removed ones.
3. *How do you detect "no relevant document"?* A calibrated cosine threshold; below it the agent returns "insufficient" and skips the LLM call entirely.
4. *What is indirect prompt injection and how do you handle it?* Instructions hidden in retrieved content. Tripwire flagging, untrusted-data wrapping, dropping findings that rely only on flagged excerpts, forced human approval, and an agent with no tools.
5. *Why local embeddings rather than an embeddings API?* $0, no key, no data leaving the server, no rate limits; the trade-off is ~300 MB of RAM, which we measured against the 512 MB free tier.
