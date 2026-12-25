"""Scripted (mock) LLM answers and fakes for the Phase 7 workflow and API tests.

The answers are written by hand for the fictional payment scenario. They test OUR code
(routing, validation, persistence, security), not how good a real model is.
"""

import time

from app.llm.budget import BudgetedLLM
from app.llm.mock import MockLLMClient
from app.mcp_client import ToolOutcome
from app.workflow.graph import WorkflowDeps

PAY = "payment-db-pool-exhaustion"

LOG = {
    "summary": "Payment requests time out because the 20-connection pool is exhausted.",
    "observations": [
        {"statement": "QueuePool limit of size 20 reached; requests time out after 30 s", "line_ids": ["L9"]},
        {"statement": "RefundReconciliationJob held a connection for 412 s", "line_ids": ["L4"]},
    ],
    "hypotheses": [
        {"statement": "RefundReconciliationJob (v2.14.0) holds pooled connections and exhausts the pool",
         "confidence": "high", "supporting_line_ids": ["L1", "L4", "L9"]},
    ],
    "missing_information": ["Pool metrics before the v2.14.0 deploy"],
    "suspicious_lines": [],
    "evidence_sufficient": True,
}

KNOWLEDGE = {
    "summary": "RB-001 covers connection pool exhaustion.",
    "findings": [{"statement": "Long-running jobs can hold pooled connections", "source_ids": ["RB-001#2"]}],
    "suggested_checks": [{"step": "Check pool metrics in_use and waiting", "requires_approval": False, "source_ids": ["RB-001#3"]}],
    "suspicious_passages": [],
    "evidence_sufficient": True,
}

DIAGNOSTIC = {
    "summary": "Simulated database status shows the pool at 20/20 with requests waiting.",
    "findings": [{"statement": "App pool 20/20 in use, 47 waiting (simulated)", "evidence_ids": ["T1"]}],
    "unavailable_evidence": [],
    "suspicious_evidence": [],
    "evidence_sufficient": True,
}

RESOLUTION = {
    "summary": "Payments fail because RefundReconciliationJob exhausts the DB connection pool (simulated demo data).",
    "confirmed_facts": [
        {"statement": "Payment requests time out waiting for a pooled connection", "evidence_ids": ["L9", "T1"]},
    ],
    "hypotheses": [
        {"statement": "RefundReconciliationJob from v2.14.0 leaks pooled connections", "confidence": "high",
         "evidence_ids": ["L4", "L9", "T1"]},
    ],
    "recommendations": [
        {"action": "Check pool metrics in_use and waiting per instance", "rationale": "Confirms exhaustion",
         "requires_approval": False, "evidence_ids": ["RB-001#3", "T1"]},
        {"action": "Roll back payment-service to v2.13.x", "rationale": "Removes the leaking job",
         "requires_approval": True, "evidence_ids": ["L1"]},
    ],
    "conflicts": [],
    "missing_information": ["Connection hold times after a rollback"],
    "suggested_priority": "critical",
    "evidence_sufficient": True,
}

DB_CALL = {"name": "check_database_status", "args": {"service": "payment-service"}}


def payment_mock(*, log=LOG, knowledge=KNOWLEDGE, diagnostic=DIAGNOSTIC, resolution=RESOLUTION, tool_steps=None) -> MockLLMClient:
    """Structured answers in the order the workflow asks: log, knowledge, diagnostic summary, resolution."""
    return MockLLMClient([log, knowledge, diagnostic, resolution], tool_steps=tool_steps if tool_steps is not None else [[DB_CALL], []])


class FakeMCP:
    """Stands in for the MCP subprocess; returns a simulated database status."""

    def __init__(self, outcome: ToolOutcome | None = None) -> None:
        self.outcome = outcome or ToolOutcome(ok=True, data={
            "data_source": "simulated", "note": "Simulated demo data.", "service": "payment-service",
            "status": "degraded", "app_pool_size": 20, "app_pool_in_use": 20, "app_pool_waiting": 47,
        })
        self.calls: list[tuple] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def call(self, name, arguments, timeout):
        self.calls.append((name, arguments))
        return self.outcome


def budgeted(mock, tokens: int = 30000, seconds: float = 240.0) -> BudgetedLLM:
    return BudgetedLLM(mock, tokens, time.monotonic() + seconds)


def workflow_deps(mock, kb, mcp=None, **budget) -> WorkflowDeps:
    fake = mcp or FakeMCP()
    return WorkflowDeps(llm=budgeted(mock, **budget), knowledge_base=lambda: kb, mcp_factory=lambda: fake)
