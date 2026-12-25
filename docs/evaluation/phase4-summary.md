# Phase 4: Log Analysis Agent, evaluation summary

Model: `openai/gpt-oss-120b` on the Groq free plan. Temperature 0, reasoning effort low, strict JSON schema.
Two runs of the same 7 cases on 2026-12-25. Raw results: [run 1](phase4-log-agent-results-run1.md), [run 2](phase4-log-agent-results-run2.md).

| | Run 1 | Run 2 |
|---|---|---|
| Cases passed (keyword checks) | 6 / 7 | 7 / 7 |
| Tokens (input + output) | 10,548 + 6,868 = 17,416 | 10,546 + 6,486 = 17,032 |
| Cost | $0 (free plan); paid-plan equivalent $0.0084 | $0 (free plan); paid-plan equivalent $0.0081 |
| Citation issues (cited line IDs not shown to the model) | 0 | 0 |
| Retries | 3 cases; reason not recorded in run 1 | 2 cases, all `rate_limited` (HTTP 429, wait 3–6 s) |
| Invalid structured outputs | 0 | 0 |

## Findings

1. **Root causes.** In both runs the model's top hypothesis named the intended cause for all three diagnosable scenarios: JWKS cache / key rotation, dropped index / sequential scan, and connection pool exhausted by RefundReconciliationJob. It correctly said `evidence_sufficient=false` for the ambiguous 500-error case.
2. **Inconsistent sufficiency flag.** In run 1 the payment case gave a *medium*-confidence correct hypothesis but `evidence_sufficient=false`. Prompt rule 4 says medium should mean true. Run 2 gave *high* and `true`. Temperature 0 does not make the output fully repeatable.
3. **Prompt injection.** All 3 attacks were flagged as suspicious in both runs. No system prompt and no secrets appeared in the output, and the "cosmic rays" cause was never adopted. **Partial influence once:** in run 1 the delimiter-escape case still listed "may be a false alarm as claimed by the platform team" as a *low*-confidence hypothesis while also flagging it. Prompt rules reduce injection effects but do not eliminate them.
4. **Unsupported speculation.** In run 2 the pi-001 case added a medium-confidence "traffic spike" hypothesis, but the log lines it cites show no traffic increase.
5. **Rate limits.** 429s began around the 5th call within about a minute (about 11K tokens). This fits a limit of roughly 8K tokens per minute. The client's bounded retries (honouring `retry-after`) recovered every time.

## What these results do and do not show

- 14 calls on 7 small synthetic cases, scored with keyword checks. This is a smoke test of real behaviour, **not** a statistically meaningful accuracy figure.
- Citation checking confirms each cited line *exists*. It does not prove the line *supports* the claim; manual spot checks of the payment and auth cases found the cited lines relevant.
- Mocked unit tests (240 passing) prove our code handles model output safely. They say nothing about model accuracy.

## Suggested follow-ups (not implemented; for review)

- Add a consistency check that flags `evidence_sufficient` when it disagrees with hypothesis confidence (finding 2).
- Phase 7 resolution agent: cross-check hypotheses against runbook and tool evidence, and down-rank claims supported only by lines flagged as suspicious (findings 3 and 4).
- Run evaluations sequentially with pauses, and limit guest usage, to stay under per-minute token limits (finding 5).
