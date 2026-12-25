# Phase 7 real end-to-end evaluation (run2-conflict-dedup)

Real uvicorn server (1 worker), real HTTP + cookies + CSRF, Groq `openai/gpt-oss-120b` (free plan), real MCP subprocess, local PostgreSQL. Answer keys were read only by the scorer, after each report was finished.

**Passed 2/2.** Tokens: 16,439 in + 5,760 out = **22,199**. Cost: $0 on the free plan (paid-plan equivalent $0.0095).

| Case | Status | Pass | Verdict / checks | Priority | Runbooks | Tools | POST s | Total s | Tokens | LLM calls | Report by |
|---|---|---|---|---|---|---|---|---|---|---|---|
| catalog-slow-query | completed | PASS | cause keywords 3/5 ['index', 'migration', '0047'] | high (exp. medium) | ['RB-003'] (exp. ['RB-003']) | get_recent_errors(catalog-db), check_database_status(catalog-db) | 0.64 | 54.4 | 15840 | 7 | resolution_agent |
| unknown-500-error | completed | PASS | honest 'insufficient evidence' [] | None (exp. low) | ['RB-004'] (exp. ['RB-004']) | get_recent_errors(order-service), check_api_health(order-service) | 0.05 | 48.6 | 6359 | 4 | fallback |

## Per-agent detail

- **catalog-slow-query**: log_analysis=completed(2710t,1.96s), knowledge=completed(2498t,1.73s), diagnostic=completed(5266t,11.17s), resolution=completed(5366t,36.68s); warnings: 1
- **unknown-500-error**: log_analysis=completed(2082t,15.82s), knowledge=completed(2593t,18.0s), diagnostic=failed(1684t,14.47s), resolution=fallback(0t,0.0s); warnings: 2

## Notes

- Purpose: limited re-check after the Resolution prompt was told not to repeat the disagreements OpsPilot already lists (run 1 showed rephrased duplicates in catalog-slow-query). In this run the log and diagnostic agents happened to agree on catalog-slow-query, so **no disagreement occurred and the duplicate fix was not exercised**; it remains unverified on real output.
- unknown-500-error: the Groq per-minute limit asked for a wait longer than 60 s during the Diagnostic Agent, so it failed and the Resolution step used the deterministic **fallback** report (no priority, evidence insufficient, the Log Agent's medium hypothesis kept unchanged). This is the designed graceful-degradation path, observed on real traffic. The scorer still counts it as an honest "insufficient evidence" outcome.
