"""Conservative evidence-consistency checks for agent findings.

Runs AFTER citation validation. The rules only ever LOWER certainty or add warnings;
they never raise a confidence level and never switch `evidence_sufficient` from false to
true. Asking the model for more certainty than it gave would be inventing evidence.

What is checked (each finding becomes a human-readable warning):
1. A medium/high hypothesis with no valid supporting line is unsupported -> lowered to low.
2. A hypothesis supported ONLY by lines flagged as possible prompt injection -> lowered to
   low (attacker-written text is not evidence).
3. A hypothesis that also cites a flagged line -> warning only.
4. evidence_sufficient=true but no medium/high hypothesis with valid support -> set to false.
5. evidence_sufficient=false while a supported medium/high hypothesis exists -> warning only
   (contradictory; left for the human reviewer, not "fixed" toward certainty).

Hypotheses are then ordered by confidence (stable), so the first one is the best supported.
These are structural checks: they cannot tell whether a cited line semantically supports
a statement. That needs a human reviewer (and, later, cross-checks with tools and runbooks).
"""

from app.agents.schemas import Hypothesis, LogAnalysis

_RANK = {"low": 0, "medium": 1, "high": 2}


def check_consistency(analysis: LogAnalysis) -> tuple[LogAnalysis, list[str]]:
    warnings: list[str] = []
    flagged = {s.line_id for s in analysis.suspicious_lines}

    hypotheses: list[Hypothesis] = []
    for i, h in enumerate(analysis.hypotheses, start=1):
        confidence = h.confidence
        ids = h.supporting_line_ids
        evidence_ids = [line_id for line_id in ids if line_id not in flagged]
        label = f"Hypothesis {i} ({h.statement[:60]!r})"  # numbered as returned by the model, before re-ordering

        if confidence != "low" and not ids:
            warnings.append(f"{label} claimed {confidence} confidence without valid supporting lines; lowered to low")
            confidence = "low"
        elif ids and not evidence_ids:
            if confidence != "low":
                warnings.append(
                    f"{label} is supported only by lines flagged as possible prompt injection; "
                    f"lowered from {confidence} to low"
                )
                confidence = "low"
            else:
                warnings.append(f"{label} is supported only by lines flagged as possible prompt injection")
        elif len(evidence_ids) < len(ids):
            warnings.append(f"{label} also cites a line flagged as possible prompt injection")

        hypotheses.append(h.model_copy(update={"confidence": confidence}))

    hypotheses.sort(key=lambda h: _RANK[h.confidence], reverse=True)

    supported_strong = any(
        h.confidence != "low" and any(line_id not in flagged for line_id in h.supporting_line_ids) for h in hypotheses
    )
    sufficient = analysis.evidence_sufficient
    if sufficient and not supported_strong:
        warnings.append(
            "Evidence was marked sufficient, but no medium- or high-confidence hypothesis has valid supporting lines; "
            "marked insufficient"
        )
        sufficient = False
    elif not sufficient and supported_strong:
        warnings.append(
            "Contradictory finding: evidence marked insufficient although a medium- or high-confidence hypothesis "
            "has supporting lines; review before relying on it"
        )

    return analysis.model_copy(update={"hypotheses": hypotheses, "evidence_sufficient": sufficient}), warnings
