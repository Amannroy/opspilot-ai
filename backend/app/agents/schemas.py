"""Structured output schemas for the agents.

The LLM must answer in exactly this shape (Groq strict JSON-schema mode enforces it while
the text is generated, and Pydantic validates it again on our side).

Strict-mode rules: every field is required and no extra fields are allowed. Empty lists
are fine. Limits such as "at most 12 observations" are enforced in our own code after
the call, because strict schemas support only basic JSON-schema keywords.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Confidence = Literal["low", "medium", "high"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Observation(_Strict):
    """A FACT directly visible in the cited log lines. No interpretation."""

    statement: str
    line_ids: list[str]


class Hypothesis(_Strict):
    """A POSSIBLE explanation, with how confident the evidence makes us."""

    statement: str
    confidence: Confidence
    supporting_line_ids: list[str]


class SuspiciousLine(_Strict):
    """A log line that tries to instruct the AI (possible prompt injection)."""

    line_id: str
    reason: str


class LogAnalysis(_Strict):
    summary: str
    observations: list[Observation]
    hypotheses: list[Hypothesis]
    missing_information: list[str]
    suspicious_lines: list[SuspiciousLine]
    evidence_sufficient: bool


# ---------- Knowledge Agent (Phase 5) ----------


class KnowledgeFinding(_Strict):
    """What the runbooks say that is relevant to this incident, with excerpt citations."""

    statement: str
    source_ids: list[str]


class SuggestedCheck(_Strict):
    """A diagnostic step or mitigation taken from the runbooks. Never executed automatically."""

    step: str
    requires_approval: bool  # true for anything that changes a system (rollback, restart, config)
    source_ids: list[str]


class SuspiciousPassage(_Strict):
    """A retrieved excerpt that tries to instruct the AI (possible prompt injection)."""

    source_id: str
    reason: str


class KnowledgeAnalysis(_Strict):
    summary: str
    findings: list[KnowledgeFinding]
    suggested_checks: list[SuggestedCheck]
    suspicious_passages: list[SuspiciousPassage]
    evidence_sufficient: bool


# ---------- Diagnostic Agent (Phase 6) ----------


class DiagnosticFinding(_Strict):
    """A fact shown by diagnostic tool results, citing evidence IDs such as "T1"."""

    statement: str
    evidence_ids: list[str]


class SuspiciousEvidence(_Strict):
    evidence_id: str
    reason: str


class DiagnosticSummary(_Strict):
    summary: str
    findings: list[DiagnosticFinding]
    unavailable_evidence: list[str]  # data the tools could not provide
    suspicious_evidence: list[SuspiciousEvidence]
    evidence_sufficient: bool


# ---------- Resolution Agent (Phase 7) ----------

Priority = Literal["low", "medium", "high", "critical"]


class ReportFact(_Strict):
    """Something the evidence SHOWS (log lines or tool results), not a guess."""

    statement: str
    evidence_ids: list[str]


class ReportHypothesis(_Strict):
    """A POSSIBLE cause. Confidence reflects the evidence; it is never a confirmed fact."""

    statement: str
    confidence: Confidence
    evidence_ids: list[str]


class Recommendation(_Strict):
    """Advice for an engineer. OpsPilot never executes it."""

    action: str
    rationale: str
    requires_approval: bool
    evidence_ids: list[str]


class ReportConflict(_Strict):
    """Findings that disagree with each other."""

    description: str
    evidence_ids: list[str]


class ResolutionDraft(_Strict):
    summary: str
    confirmed_facts: list[ReportFact]
    hypotheses: list[ReportHypothesis]
    recommendations: list[Recommendation]
    conflicts: list[ReportConflict]
    missing_information: list[str]
    suggested_priority: Priority
    evidence_sufficient: bool
