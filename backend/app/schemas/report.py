"""The final investigation report: validated, stored as JSON in PostgreSQL, shown to the owner.

Everything in it has passed our own checks: every evidence ID cited anywhere in the report
appears in `evidence`, each evidence item says where it came from (`data_source`), and
statements were redacted. Only CITED log lines are stored, never the whole uploaded log.
"""

from typing import Literal

from pydantic import BaseModel

from app.agents.schemas import Priority, Recommendation, ReportConflict, ReportFact, ReportHypothesis

REPORT_VERSION = 1

AgentName = Literal["log_analysis", "knowledge", "diagnostic", "resolution"]


class EvidenceRef(BaseModel):
    id: str  # "L12" (log line), "RB-001#2" (runbook excerpt), "T1" (diagnostic tool result)
    kind: Literal["log_line", "runbook_excerpt", "tool_result"]
    # simulated = fictional ShopKart demo data; user_provided = uploaded by the user, not verified
    # by OpsPilot; live = actually collected from OpsPilot's controlled test service.
    data_source: str
    source: str  # human-readable origin, e.g. "check_database_status(payment-service)"
    excerpt: str  # short, redacted


class AgentRun(BaseModel):
    """What one agent did in this investigation (the audit trail shown in the UI)."""

    agent: AgentName
    status: Literal["completed", "insufficient", "skipped", "failed", "fallback"]
    reason: str | None = None  # why it was skipped / failed / fell back (safe text)
    model: str | None = None
    total_tokens: int = 0
    latency_seconds: float = 0.0
    details: dict = {}  # e.g. tools called, rejected tool calls, retrieved runbooks


class ReportUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    llm_calls: int = 0
    latency_seconds: float = 0.0


class InvestigationReport(BaseModel):
    report_version: int = REPORT_VERSION
    generated_by: Literal["resolution_agent", "fallback"]
    summary: str
    data_notice: str  # simulated demo data vs user-provided logs, in plain words
    evidence_sufficient: bool
    suggested_priority: Priority | None  # None when no synthesis was possible
    confirmed_facts: list[ReportFact]  # shown directly by cited log lines or tool results
    hypotheses: list[ReportHypothesis]  # possible causes, best supported first; never facts
    recommendations: list[Recommendation]  # advice only, never executed by OpsPilot
    conflicts: list[ReportConflict]
    missing_information: list[str]
    evidence: list[EvidenceRef]  # every ID cited above, and only those
    suspicious_inputs: list[str]  # possible prompt-injection attempts that were ignored
    warnings: list[str]  # citation fixes, confidence downgrades, contradictions
    agents: list[AgentRun]
    route: list[str] = []  # the supervisor's decisions, in order (why each agent ran or was skipped)
    usage: ReportUsage
