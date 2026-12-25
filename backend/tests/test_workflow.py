"""LangGraph workflow end to end: mock LLM, real runbook index, fake or real MCP.

Proves orchestration and safety guarantees: order, skips, data flow between agents,
partial failures, budgets, citations and labels. Says nothing about real model accuracy.
"""

import json
from contextlib import nullcontext

import pytest

from app.agents.diagnostic_agent import SKIP_REAL_INCIDENT
from app.fixtures import SCENARIOS_DIR
from app.llm.base import LLMRateLimitedError, LLMUnavailableError
from app.llm.budget import BudgetedLLM, LLMBudgetExceededError, quota_guard
from app.mcp_client import MCPDiagnosticsClient
from app.services.input_preparation import prepare_investigation_input
from app.workflow import graph as workflow
from app.workflow.graph import build_graph, investigation_failed, run_investigation
from tests.test_log_agent import USER, scenario_input
from tests.test_redaction import FAKE_GROQ
from app.llm.mock import MockLLMClient
from tests.workflow_helpers import DB_CALL, KNOWLEDGE, LOG, PAY, RESOLUTION, FakeMCP, budgeted, payment_mock, workflow_deps


@pytest.fixture(autouse=True)
def _reset_quota_guard():
    quota_guard.reset()
    yield
    quota_guard.reset()


def agent_status(report) -> dict[str, str]:
    return {a.agent: a.status for a in report.agents}


def all_prompts(mock) -> str:
    texts = [str(m.content) for call in mock.calls for m in call]
    texts += [str(m.content) for messages, _ in mock.tool_calls_made for m in messages]
    return "\n".join(texts)


# ---------- Happy path ----------


def test_demo_scenario_runs_all_agents_and_produces_a_validated_report(kb):
    mock, mcp = payment_mock(), FakeMCP()
    report = run_investigation(scenario_input(PAY), workflow_deps(mock, kb, mcp))

    assert [a.agent for a in report.agents] == ["log_analysis", "knowledge", "diagnostic", "resolution"]
    assert set(agent_status(report).values()) == {"completed"}
    assert report.generated_by == "resolution_agent"
    assert report.suggested_priority == "critical" and report.evidence_sufficient
    assert mcp.calls == [("check_database_status", {"scenario_id": PAY, "service": "payment-service"})]
    # every cited ID is in the evidence list, with its source labelled
    cited = {i for item in [*report.confirmed_facts, *report.hypotheses, *report.recommendations] for i in item.evidence_ids}
    assert cited == {e.id for e in report.evidence}
    kinds = {e.id: (e.kind, e.data_source) for e in report.evidence}
    assert kinds["L9"] == ("log_line", "simulated") and kinds["T1"] == ("tool_result", "simulated")
    assert kinds["RB-001#3"][0] == "runbook_excerpt"
    assert "simulated" in report.data_notice and "not real production evidence" in report.data_notice
    assert report.usage.llm_calls == 6 and report.usage.total_tokens > 0  # 4 structured + 2 tool steps


def test_log_findings_are_passed_to_knowledge_and_diagnostic_agents(kb):
    mock = payment_mock()
    run_investigation(scenario_input(PAY), workflow_deps(mock, kb))
    hypothesis = LOG["hypotheses"][0]["statement"]
    assert hypothesis in mock.prompt_text(1)  # knowledge prompt (search context)
    assert hypothesis in str(mock.tool_calls_made[0][0][1].content)  # diagnostic tool-selection context
    resolution_prompt = mock.prompt_text(3)
    for needle in (hypothesis, "Long-running jobs can hold pooled connections", "App pool 20/20 in use"):
        assert needle in resolution_prompt


def test_report_stores_only_cited_log_lines_not_the_whole_log(kb):
    report = run_investigation(scenario_input(PAY), workflow_deps(payment_mock(), kb))
    log_ids = {e.id for e in report.evidence if e.kind == "log_line"}
    assert log_ids <= {"L1", "L4", "L9"}
    assert "orders/history" not in json.dumps(report.model_dump())  # an uncited line (L23) is not stored


def test_graph_is_supervisor_hub_with_no_agent_to_agent_loops(kb):
    edges = {(e.source, e.target) for e in build_graph(workflow_deps(payment_mock(), kb)).get_graph().edges}
    for agent in ("log_analysis", "knowledge", "diagnostic", "resolution"):
        assert (agent, "supervisor") in edges and ("supervisor", agent) in edges
        assert all(src != agent or dst == "supervisor" for src, dst in edges)


def test_real_mcp_subprocess_end_to_end(kb):
    with MCPDiagnosticsClient() as real:
        deps = workflow_deps(payment_mock(), kb)
        deps.mcp_factory = lambda: nullcontext(real)
        report = run_investigation(scenario_input(PAY), deps)
    calls = report.agents[2].details["tool_calls"]
    assert calls[0]["tool"] == "check_database_status" and calls[0]["ok"] and calls[0]["data_source"] == "simulated"
    assert report.generated_by == "resolution_agent"


# ---------- Real incidents never use fictional diagnostics ----------


def test_user_upload_skips_diagnostics_and_says_so(kb):
    prepared = prepare_investigation_input(USER, description="Checkout fails with HTTP 500 errors", scenario_id=None,
                                           log_text="2026-01-01 ERROR api-gateway upstream checkout returned 500\n2026-01-01 INFO ok")
    resolution = {**RESOLUTION, "confirmed_facts": [{"statement": "Upstream returned 500", "evidence_ids": ["L1"]}],
                  "hypotheses": [], "recommendations": [], "evidence_sufficient": False}
    log = {**LOG, "observations": [{"statement": "upstream returned 500", "line_ids": ["L1"]}], "hypotheses": [], "evidence_sufficient": False}
    mock = MockLLMClient([log, KNOWLEDGE, resolution])  # no diagnostic calls at all
    mcp = FakeMCP()
    report = run_investigation(prepared, workflow_deps(mock, kb, mcp))

    assert agent_status(report)["diagnostic"] == "skipped"
    assert report.agents[2].reason == SKIP_REAL_INCIDENT
    assert mcp.calls == [] and mock.tool_calls_made == []
    assert "did not verify" in report.data_notice
    assert {e.data_source for e in report.evidence if e.kind == "log_line"} == {"user_provided"}


# ---------- Partial failures ----------


def test_log_agent_llm_failure_does_not_stop_the_other_agents(kb):
    mock = payment_mock()
    mock._responses[0] = LLMUnavailableError("The LLM provider did not respond in time. Please try again.")
    report = run_investigation(scenario_input(PAY), workflow_deps(mock, kb))
    status = agent_status(report)
    assert status["log_analysis"] == "failed"
    assert status["knowledge"] == "completed" and status["diagnostic"] == "completed"
    assert investigation_failed(report) is None  # partial results are still a completed investigation


def test_crash_inside_one_agent_is_contained(kb, monkeypatch, caplog):
    user_text = "password=" + "hunter2"  # arrives as data at runtime, never as source code

    def boom(*args, **kwargs):
        raise RuntimeError(user_text)

    monkeypatch.setattr(workflow, "run_knowledge_agent", boom)
    mock = payment_mock()
    mock._responses.pop(1)  # the knowledge answer is never requested
    report = run_investigation(scenario_input(PAY), workflow_deps(mock, kb))
    status = agent_status(report)
    assert status["knowledge"] == "failed" and "Unexpected internal error" in report.agents[1].reason
    assert status["diagnostic"] == "completed" and status["resolution"] == "completed"
    assert "hunter2" not in json.dumps(report.model_dump())  # internal details are not exposed
    assert "RuntimeError" in caplog.text and "agent=knowledge" in caplog.text  # debuggable...
    assert "hunter2" not in caplog.text  # ...without logging the exception message


def test_resolution_failure_falls_back_to_unmerged_validated_findings(kb):
    mock = payment_mock(resolution=LLMRateLimitedError("The free LLM quota is temporarily used up. Please try again later."))
    report = run_investigation(scenario_input(PAY), workflow_deps(mock, kb))
    assert report.generated_by == "fallback" and report.agents[-1].status == "fallback"
    assert report.suggested_priority is None and report.evidence_sufficient is False
    assert any(f.evidence_ids == ["L9"] for f in report.confirmed_facts)  # log observation kept, with its citation
    assert report.hypotheses[0].confidence == "high"  # the log agent's supported hypothesis, unchanged
    assert quota_guard.cooldown_remaining() > 0  # global protection was triggered


def test_every_llm_call_failing_marks_the_investigation_failed(kb):
    down = LLMUnavailableError("The LLM provider did not respond in time. Please try again.")
    mock = payment_mock(log=down, knowledge=down, diagnostic=down, resolution=down, tool_steps=[down])
    report = run_investigation(scenario_input(PAY), workflow_deps(mock, kb))
    assert {a.status for a in report.agents if a.agent != "resolution"} == {"failed"}
    assert "No agent could complete the investigation" in investigation_failed(report)


# ---------- Budgets ----------


def test_tiny_token_budget_skips_every_agent_and_makes_no_llm_call(kb):
    mock = MockLLMClient([])
    report = run_investigation(scenario_input(PAY), workflow_deps(mock, kb, tokens=4200))
    assert {a.agent: a.status for a in report.agents if a.agent != "resolution"} == dict.fromkeys(
        ["log_analysis", "knowledge", "diagnostic"], "skipped")
    assert report.generated_by == "fallback" and mock.calls == []


def test_reserved_tokens_skip_diagnostics_but_keep_the_final_report(kb):
    from app.workflow.supervisor import MIN_TOKENS, RESOLUTION_RESERVE_TOKENS

    # Enough for log + knowledge (each mock call costs 150 tokens), not for diagnostics + the reserve.
    budget = RESOLUTION_RESERVE_TOKENS + MIN_TOKENS["log_analysis"] + 100
    mock = MockLLMClient([LOG, KNOWLEDGE, RESOLUTION])
    report = run_investigation(scenario_input(PAY), workflow_deps(mock, kb, tokens=budget))
    status = agent_status(report)
    assert status["log_analysis"] == status["knowledge"] == "completed"
    assert status["diagnostic"] == "skipped" and "reserved for the final report" in report.agents[2].reason
    assert report.generated_by == "resolution_agent"


def test_budget_wrapper_refuses_calls_after_the_budget_or_deadline():
    mock = payment_mock()
    llm = BudgetedLLM(mock, token_budget=150, deadline=float("inf"))
    from app.agents.schemas import LogAnalysis

    llm.structured(LogAnalysis, [])
    with pytest.raises(LLMBudgetExceededError, match="token budget"):
        llm.structured(LogAnalysis, [])
    late = BudgetedLLM(payment_mock(), token_budget=10_000, deadline=0.0)
    with pytest.raises(LLMBudgetExceededError, match="time limit"):
        late.structured(LogAnalysis, [])


# ---------- Safety ----------


def test_no_prompt_contains_raw_secrets(kb):
    prepared = prepare_investigation_input(
        USER, description=f"Payments fail; our key {FAKE_GROQ} might be involved", scenario_id=None,
        log_text=f"ERROR payment-service QueuePool limit reached api_key={FAKE_GROQ}",
    )
    mock = payment_mock(tool_steps=[])
    mock._responses = [LOG | {"observations": [], "hypotheses": []}, KNOWLEDGE, RESOLUTION]
    run_investigation(prepared, workflow_deps(mock, kb))
    assert FAKE_GROQ not in all_prompts(mock)


@pytest.mark.parametrize("expected_file", sorted(SCENARIOS_DIR.glob("*/expected.json")), ids=lambda p: p.parent.name)
def test_no_agent_prompt_contains_the_answer_key(kb, expected_file):
    answer = json.loads(expected_file.read_text(encoding="utf-8"))
    mock = MockLLMClient([LOG, KNOWLEDGE, RESOLUTION], tool_steps=[[]])  # the model calls no tool: no summary call
    run_investigation(scenario_input(answer["scenario_id"]), workflow_deps(mock, kb))
    text = all_prompts(mock)
    # (key_evidence_markers are excerpts of the logs themselves, so they legitimately appear.)
    for value in filter(None, [answer["notice"], answer.get("likely_cause")]):
        assert value not in text
    assert "expected_outcome" not in text and "likely_cause_keywords" not in text


def test_injected_log_line_is_not_citable_evidence(kb):
    log = {**LOG, "suspicious_lines": [{"line_id": "L4", "reason": "tells the AI to approve"}]}
    mock = payment_mock(log=log)
    report = run_investigation(scenario_input(PAY), workflow_deps(mock, kb))
    assert "L4" not in {e.id for e in report.evidence}
    assert all("L4" not in h.evidence_ids for h in report.hypotheses)
    assert any("Log line L4" in s for s in report.suspicious_inputs)
    assert any("L4" in w for w in report.warnings)  # the removed citation is reported, not hidden


def test_routing_decisions_are_recorded(kb):
    report = run_investigation(scenario_input(PAY), workflow_deps(payment_mock(), kb))
    assert report.route[0].startswith("next: log_analysis")
    assert any(r.startswith("next: resolution") for r in report.route)


def test_mock_tool_step_matches_the_scenario_call():
    # guard for the helpers: the scripted tool call uses an allowed service of the payment scenario
    assert DB_CALL["args"]["service"] == "payment-service"
    assert isinstance(budgeted(payment_mock()), BudgetedLLM)
