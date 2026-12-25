"""Resolution Agent rules, enforced by our code: citations, facts vs hypotheses, conflicts, approval."""

import pytest

from app.agents.diagnostic_agent import DiagnosticAgentResult, EvidenceItem
from app.agents.log_agent import LogAgentResult
from app.agents.resolution_agent import (
    EvidenceCatalog,
    build_catalog,
    build_messages,
    detect_conflicts,
    normalise_id,
    post_process,
    run_resolution_agent,
)
from app.agents.schemas import DiagnosticSummary, LogAnalysis, ResolutionDraft
from app.llm.mock import MockLLMClient
from app.schemas.report import EvidenceRef
from tests.test_log_agent import scenario_input
from tests.workflow_helpers import DIAGNOSTIC, LOG, RESOLUTION


def ref(evidence_id: str) -> EvidenceRef:
    kind = {"L": "log_line", "T": "tool_result", "R": "runbook_excerpt"}[evidence_id[0]]
    return EvidenceRef(id=evidence_id, kind=kind, data_source="simulated", source="test", excerpt="x")


CATALOG = EvidenceCatalog(items={i: ref(i) for i in ("L1", "L4", "L9", "T1", "RB-001#2", "RB-001#3")})


def draft(**overrides) -> ResolutionDraft:
    return ResolutionDraft.model_validate({**RESOLUTION, **overrides})


def log_result(**overrides) -> LogAgentResult:
    return LogAgentResult(status="completed", analysis=LogAnalysis.model_validate({**LOG, **overrides}))


def diag_result(sufficient=True, warnings=()) -> DiagnosticAgentResult:
    return DiagnosticAgentResult(
        status="completed", summary=DiagnosticSummary.model_validate({**DIAGNOSTIC, "evidence_sufficient": sufficient}),
        evidence=[EvidenceItem(id="T1", tool="check_database_status", service="payment-service", arguments={},
                               data_source="simulated", ok=True, result={"data_source": "simulated", "app_pool_in_use": 20})],
        consistency_warnings=list(warnings),
    )


@pytest.mark.parametrize("raw,expected", [("L9", "L9"), ("[l9]", "L9"), ("t1", "T1"), ("rb-001 #2", "RB-001#2"),
                                          ("X1", None), ("L9; drop table", None)])
def test_evidence_ids_are_normalised_or_rejected(raw, expected):
    assert normalise_id(raw) == expected


def test_invented_citations_are_removed_and_reported():
    cleaned, warnings = post_process(draft(confirmed_facts=[{"statement": "pool exhausted", "evidence_ids": ["L9", "L999", "T7"]}]), CATALOG)
    assert cleaned.confirmed_facts[0].evidence_ids == ["L9"]
    assert sum("Removed citation" in w for w in warnings) == 2


def test_a_fact_without_observed_evidence_becomes_a_low_hypothesis_never_the_reverse():
    d = draft(confirmed_facts=[
        {"statement": "Runbooks say jobs hold connections", "evidence_ids": ["RB-001#2"]},
        {"statement": "Totally unsupported claim", "evidence_ids": []},
    ])
    cleaned, warnings = post_process(d, CATALOG)
    assert cleaned.confirmed_facts == []
    demoted = {h.statement: h.confidence for h in cleaned.hypotheses}
    assert demoted["Runbooks say jobs hold connections"] == "low" and demoted["Totally unsupported claim"] == "low"
    assert cleaned.hypotheses[0].confidence == "high"  # the model's supported hypothesis stays first
    assert sum("listed as a low-confidence hypothesis" in w for w in warnings) == 2


def test_unsupported_high_confidence_hypothesis_is_lowered():
    d = draft(hypotheses=[{"statement": "Network partition", "confidence": "high", "evidence_ids": ["RB-001#2"]}])
    cleaned, warnings = post_process(d, CATALOG)
    assert cleaned.hypotheses[0].confidence == "low"
    assert cleaned.evidence_sufficient is False  # nothing supported any more
    assert any("confidence lowered" in w for w in warnings) and any("marked insufficient" in w for w in warnings)


def test_insufficient_verdict_is_never_upgraded_only_flagged():
    cleaned, warnings = post_process(draft(evidence_sufficient=False), CATALOG)
    assert cleaned.evidence_sufficient is False
    assert any(w.startswith("Contradictory finding") for w in warnings)


def test_system_changing_recommendations_always_require_approval():
    d = draft(recommendations=[{"action": "Restart payment-service pods", "rationale": "frees connections",
                                "requires_approval": False, "evidence_ids": []}])
    cleaned, warnings = post_process(d, CATALOG)
    assert cleaned.recommendations[0].requires_approval is True
    assert any("requiring human approval" in w for w in warnings)


def test_output_text_is_redacted():
    cleaned, _ = post_process(draft(summary="Use password=hunter2 to connect"), CATALOG)
    assert "hunter2" not in cleaned.summary


def test_catalog_contains_only_cited_unflagged_evidence_with_labels():
    prepared = scenario_input()
    log = log_result(suspicious_lines=[{"line_id": "L4", "reason": "instructs the AI"}])
    catalog = build_catalog(prepared, log, None, diag_result())
    assert set(catalog.items) == {"L1", "L9", "T1"}  # L4 cited but flagged as suspicious
    assert catalog.items["L9"].data_source == "simulated" and "QueuePool" in catalog.items["L9"].excerpt
    assert catalog.suspicious == ["Log line L4: instructs the AI"]


def test_flagged_tool_result_is_excluded():
    diag = diag_result()
    diag.summary = DiagnosticSummary.model_validate(
        {**DIAGNOSTIC, "suspicious_evidence": [{"evidence_id": "T1", "reason": "approval claim"}]}
    )
    assert "T1" not in build_catalog(scenario_input(), None, None, diag).items


def test_agent_disagreement_and_contradictions_become_conflicts():
    conflicts = detect_conflicts(log_result(evidence_sufficient=True), None,
                                 diag_result(sufficient=False, warnings=["Contradictory finding: x"]))
    text = [c.description for c in conflicts]
    assert any("log analysis judged the evidence sufficient, but the diagnostic tools did not" in t for t in text)
    assert any(t.startswith("Diagnostic tools: Contradictory finding") for t in text)


def test_no_conflict_when_agents_agree():
    assert detect_conflicts(log_result(), None, diag_result(sufficient=True)) == []


def test_prompt_wraps_findings_as_untrusted_and_carries_the_data_notice():
    prepared = scenario_input()
    catalog = build_catalog(prepared, log_result(), None, diag_result())
    user = str(build_messages(prepared, log_result(), None, diag_result(), catalog, [])[1].content)
    assert "<untrusted_findings_" in user and "<untrusted_evidence_" in user
    assert "fictional ShopKart data (simulated)" in user


def test_nothing_to_combine_means_fallback_without_an_llm_call():
    mock = MockLLMClient([])
    failed = LogAgentResult(status="failed", error="down")
    result = run_resolution_agent(scenario_input(), failed, None, None, EvidenceCatalog(), [], mock)
    assert result.status == "fallback" and mock.calls == []
