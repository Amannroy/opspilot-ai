"""Rule-based supervisor: deterministic routing, skips, budgets, no loops."""

import pytest

from app.agents.diagnostic_agent import SKIP_REAL_INCIDENT
from app.workflow.supervisor import FINISH, RESOLUTION_RESERVE_TOKENS, decide_next
from tests.test_log_agent import USER, scenario_input
from app.services.input_preparation import prepare_investigation_input

PAY = "payment-db-pool-exhaustion"
PLENTY = dict(remaining_tokens=30000, remaining_seconds=240.0)


def scenario():
    return scenario_input(PAY)


def upload():
    return prepare_investigation_input(USER, description="Checkout fails with HTTP 500 errors", scenario_id=None,
                                       log_text="2026-01-01 ERROR api boom\n2026-01-01 INFO ok")


def no_logs():
    return prepare_investigation_input(USER, description="Checkout fails with HTTP 500 errors", scenario_id=None)


def walk(prepared, **budget):
    """Run the supervisor to the end as the graph would; return the run order and skips."""
    visited, order, skips = [], [], {}
    for _ in range(10):
        d = decide_next(visited, prepared, **budget)
        for agent, reason in d.skipped:
            skips[agent] = reason
            visited.append(agent)
        if d.next == FINISH:
            return order, skips
        order.append(d.next)
        visited.append(d.next)
    raise AssertionError("supervisor did not finish")


def test_demo_scenario_runs_every_agent_once_in_order():
    order, skips = walk(scenario(), **PLENTY)
    assert order == ["log_analysis", "knowledge", "diagnostic", "resolution"]
    assert skips == {}


def test_user_upload_never_runs_fictional_diagnostics():
    order, skips = walk(upload(), **PLENTY)
    assert order == ["log_analysis", "knowledge", "resolution"]
    assert skips == {"diagnostic": SKIP_REAL_INCIDENT}


def test_description_only_skips_log_analysis_and_diagnostics():
    order, skips = walk(no_logs(), **PLENTY)
    assert order == ["knowledge", "resolution"]
    assert skips["log_analysis"] == "No logs were supplied."


def test_low_token_budget_skips_agents_but_resolution_always_runs():
    order, skips = walk(scenario(), remaining_tokens=RESOLUTION_RESERVE_TOKENS + 100, remaining_seconds=240.0)
    assert order == ["resolution"]
    assert set(skips) == {"log_analysis", "knowledge", "diagnostic"}
    assert all("token budget" in r for r in skips.values())


def test_time_limit_skips_remaining_agents():
    order, skips = walk(scenario(), remaining_tokens=30000, remaining_seconds=5.0)
    assert order == ["resolution"]
    assert all("time limit" in r for r in skips.values())


@pytest.mark.parametrize("visited", [["log_analysis"], ["log_analysis", "knowledge"]])
def test_already_visited_agents_are_never_run_again(visited):
    d = decide_next(list(visited), scenario(), **PLENTY)
    assert d.next not in visited


def test_after_resolution_the_workflow_finishes():
    d = decide_next(["log_analysis", "knowledge", "diagnostic", "resolution"], scenario(), **PLENTY)
    assert d.next == FINISH
