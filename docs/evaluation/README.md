# Evaluation results index

Two kinds of evaluation exist, and they prove different things:

| Kind | Uses a real LLM? | Runs in CI? | What it shows |
|---|---|---|---|
| **Real evaluations** (files below) | Yes, Groq free plan | No (needs a key, costs quota, results vary) | How the real model behaves on the fictional ShopKart cases. Small samples: real behaviour, not a reliable accuracy figure. |
| **Offline evaluation** (`backend/scripts/eval_offline.py`) | No: scripted model outputs, including deliberately bad ones | Yes | That OpsPilot's own guarantees hold whatever the model says (citations, fact/hypothesis rules, injection handling, tool allowlist, approval flags, no ticket without a human). Plus invariant checks on the recorded real reports. It says nothing about model accuracy. |

**All real results are kept as they were produced, failures included.** Files are never edited after a run, except clearly labelled notes or corrections appended at the end.

| Phase | Run | Cases passed | Tokens | Notes |
|---|---|---|---|---|
| 4 Log Agent | [run 1](phase4-log-agent-results-run1.md) | **6/7** (payment: evidence marked insufficient) | 17,416 | first real run |
| 4 Log Agent | [run 2](phase4-log-agent-results-run2.md) | 7/7 | 17,032 | same prompts, different outcome: results vary between runs |
| 4 Log Agent | [run 3](phase4-log-agent-results-run3-consistency.md) | **6/7** (payment: insufficient; contradiction flagged) | 17,221 | after consistency checks; [summary](phase4-summary.md) |
| 5 Knowledge Agent | [run 1](phase5-knowledge-agent-results-run1.md) | 6/6 | 12,034 (+11,424 Log Agent) | before context expansion |
| 5 Knowledge Agent | [run 2](phase5-knowledge-agent-results-run2.md) | 6/6 | 12,418 (+12,001 Log Agent) | after context expansion |
| 6 Diagnostic Agent | [run 1](phase6-diagnostic-agent-results-run1.md) | 6/6 | 28,813 | tool-output injection case **not exercised** in this run (see next row) |
| 6 Diagnostic Agent | [tool-output injection re-run](phase6-diagnostic-agent-results-run1-tool-output-injection.md) | 1/1 | 4,723 | includes a scorer-correction note |
| 7 End to end | [run 1](phase7-e2e-results-run1.md) + [reports](phase7-e2e-run1-reports.json) | 7/7 | 82,920 | conservative sufficiency and duplicated conflicts observed (see notes) |
| 7 End to end | [run 2](phase7-e2e-results-run2-conflict-dedup.md) + [reports](phase7-e2e-run2-conflict-dedup-reports.json) | 2/2 | 22,199 | unknown-500 used the **fallback** report (rate limit); duplicate fix not exercised |
| 8 Offline (no LLM) | [latest saved run](phase8-offline-eval.md) | 11/11 adversarial cases, 9/9 recorded reports | 0 | regenerate with `uv run python -m scripts.eval_offline --markdown ...`; also runs in pytest |
| 9 Full stack in a browser | [run 1](phase9-fullstack-browser-run1.md) | 2/2 | 24,061 | real UI → proxy → API → Groq; guest approve and own-incident injection upload; one label bug found and fixed |

Scoring in all real runs is keyword-based (see each file). Total real-LLM spend so far: $0 (free plan).
