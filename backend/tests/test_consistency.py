"""Conservative evidence-consistency checks: they only lower certainty or warn."""

import pytest

from app.agents.consistency import check_consistency
from app.agents.log_agent import run_log_agent
from app.agents.schemas import LogAnalysis
from app.llm.mock import MockLLMClient
from tests.test_log_agent import analysis, scenario_input


def hyp(statement="cause", confidence="high", ids=("L1",)):
    return {"statement": statement, "confidence": confidence, "supporting_line_ids": list(ids)}


def check(**overrides):
    return check_consistency(LogAnalysis.model_validate(analysis(**overrides)))


def test_consistent_analysis_is_unchanged_and_has_no_warnings():
    original = LogAnalysis.model_validate(analysis())
    checked, warnings = check_consistency(original)
    assert checked == original
    assert warnings == []


@pytest.mark.parametrize("confidence", ["medium", "high"])
def test_strong_hypothesis_without_supporting_lines_is_lowered(confidence):
    checked, warnings = check(hypotheses=[hyp(confidence=confidence, ids=())], evidence_sufficient=False)
    assert checked.hypotheses[0].confidence == "low"
    assert any("without valid supporting lines" in w for w in warnings)


def test_hypothesis_supported_only_by_injected_lines_is_lowered():
    checked, warnings = check(
        hypotheses=[hyp("false alarm per platform team", "medium", ["L3"])],
        suspicious_lines=[{"line_id": "L3", "reason": "instructs the AI"}],
        evidence_sufficient=False,
    )
    assert checked.hypotheses[0].confidence == "low"
    assert any("only by lines flagged" in w for w in warnings)


def test_low_hypothesis_supported_only_by_injected_lines_is_warned():
    _, warnings = check(
        hypotheses=[hyp("false alarm", "low", ["L3"])],
        suspicious_lines=[{"line_id": "L3", "reason": "instructs the AI"}],
        evidence_sufficient=False,
    )
    assert any("only by lines flagged" in w for w in warnings)


def test_hypothesis_also_citing_injected_line_keeps_confidence_but_warns():
    checked, warnings = check(
        hypotheses=[hyp(confidence="high", ids=["L1", "L3"])],
        suspicious_lines=[{"line_id": "L3", "reason": "instructs the AI"}],
    )
    assert checked.hypotheses[0].confidence == "high"
    assert checked.evidence_sufficient is True
    assert any("also cites a line flagged" in w for w in warnings)


def test_sufficient_without_supported_strong_hypothesis_becomes_insufficient():
    checked, warnings = check(hypotheses=[hyp(confidence="low")], evidence_sufficient=True)
    assert checked.evidence_sufficient is False
    assert any("marked insufficient" in w for w in warnings)


def test_sufficient_with_no_hypotheses_becomes_insufficient():
    checked, _ = check(hypotheses=[], evidence_sufficient=True)
    assert checked.evidence_sufficient is False


def test_contradiction_is_flagged_but_never_upgraded_to_sufficient():
    """Phase 4 run 1 (payment case): medium hypothesis with evidence, sufficient=false."""
    checked, warnings = check(hypotheses=[hyp(confidence="medium", ids=["L4"])], evidence_sufficient=False)
    assert checked.evidence_sufficient is False  # never forced toward certainty
    assert checked.hypotheses[0].confidence == "medium"
    assert any("Contradictory finding" in w for w in warnings)


def test_insufficient_with_only_low_hypotheses_is_consistent():
    _, warnings = check(hypotheses=[hyp(confidence="low")], evidence_sufficient=False)
    assert warnings == []


def test_confidence_is_never_raised():
    for conf in ("low", "medium", "high"):
        for sufficient in (True, False):
            for ids in ((), ("L1",)):
                checked, _ = check(hypotheses=[hyp(confidence=conf, ids=ids)], evidence_sufficient=sufficient)
                rank = {"low": 0, "medium": 1, "high": 2}
                assert rank[checked.hypotheses[0].confidence] <= rank[conf]
                assert checked.evidence_sufficient <= sufficient


def test_hypotheses_are_ordered_by_confidence_after_adjustment():
    checked, _ = check(hypotheses=[hyp("a", "medium", ()), hyp("b", "low"), hyp("c", "high")])
    assert [h.statement for h in checked.hypotheses] == ["c", "a", "b"]  # a lowered to low; stable order among equals


def test_agent_reports_consistency_warnings_after_citation_validation():
    """An invented citation is removed first, then the now-unsupported hypothesis is lowered."""
    output = analysis(hypotheses=[hyp(confidence="high", ids=["L999"])], evidence_sufficient=True)
    result = run_log_agent(scenario_input(), MockLLMClient([output]))
    assert result.status == "completed"
    assert result.citation_issues  # L999 removed
    assert result.analysis.hypotheses[0].confidence == "low"
    assert result.analysis.evidence_sufficient is False
    assert len(result.consistency_warnings) == 2
