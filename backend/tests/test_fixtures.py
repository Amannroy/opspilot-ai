"""Fixture tests: the ShopKart demo data loads, validates and is clearly labelled simulated."""

import json

import pytest

from app.fixtures import (
    SCENARIOS_DIR,
    get_scenario,
    list_runbooks,
    list_scenarios,
    load_company,
    load_scenario_logs,
    load_scenario_metrics,
    scenario_ids,
)

EXPECTED_SCENARIOS = {
    "payment-db-pool-exhaustion",
    "auth-jwt-key-mismatch",
    "catalog-slow-query",
    "unknown-500-error",
}


def test_all_four_scenarios_exist():
    assert set(scenario_ids()) == EXPECTED_SCENARIOS


@pytest.mark.parametrize("scenario_id", sorted(EXPECTED_SCENARIOS))
def test_scenario_loads_with_logs_and_simulated_metrics(scenario_id):
    scenario = get_scenario(scenario_id)
    metrics = load_scenario_metrics(scenario_id)
    logs = load_scenario_logs(scenario_id)

    assert scenario.id == scenario_id
    assert scenario.data_source == "simulated"
    assert metrics.data_source == "simulated"
    assert metrics.scenario_id == scenario_id
    assert metrics.service == scenario.service
    assert len(logs.splitlines()) >= 5
    # Time-series metrics must line up (same number of points in every series).
    lengths = {len(v) for k, v in metrics.system.model_dump().items()}
    assert len(lengths) == 1


@pytest.mark.parametrize("bad_id", ["../../.env", "unknown", "", "payment-db-pool-exhaustion/../x"])
def test_unknown_or_malicious_scenario_ids_are_rejected(bad_id):
    with pytest.raises(KeyError):
        get_scenario(bad_id)
    with pytest.raises(KeyError):
        load_scenario_logs(bad_id)


def test_runbooks_load_with_unique_ids():
    runbooks = list_runbooks()
    ids = [rb.id for rb in runbooks]
    assert ids == ["RB-001", "RB-002", "RB-003", "RB-004", "RB-005"]
    for rb in runbooks:
        assert rb.title and rb.services and rb.content.startswith(f"# {rb.id}")


@pytest.mark.parametrize("scenario_id", sorted(EXPECTED_SCENARIOS))
def test_evaluation_answers_reference_real_runbooks(scenario_id):
    expected = json.loads((SCENARIOS_DIR / scenario_id / "expected.json").read_text(encoding="utf-8"))
    runbook_ids = {rb.id for rb in list_runbooks()}
    assert expected["scenario_id"] == scenario_id
    assert set(expected["relevant_runbooks"]) <= runbook_ids
    assert expected["expected_outcome"] in {"diagnosis", "insufficient_evidence"}


def test_scenario_models_never_include_evaluation_answers():
    # The agent-facing scenario must not leak the answer key.
    for scenario in list_scenarios():
        dumped = scenario.model_dump()
        assert "likely_cause" not in dumped and "relevant_runbooks" not in dumped


def test_company_is_marked_fictional():
    company = load_company()
    assert company["company"] == "ShopKart"
    assert "FICTIONAL" in company["notice"]
    service_ids = {s["id"] for s in company["services"]}
    assert {s.service for s in list_scenarios()} <= service_ids
