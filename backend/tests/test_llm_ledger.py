"""Daily LLM ledger and retry-aware budgets: the deployment must stay under the free provider's
daily request and token limits, counting retries, failed attempts and every agent call."""

from datetime import UTC, datetime, timedelta

import pytest
from langchain_core.messages import HumanMessage
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.db.models import LLMUsage
from app.llm import ledger
from app.llm.base import LLMRateLimitedError, LLMUnavailableError, StructuredResponse, TokenUsage
from app.llm.budget import BudgetedLLM, LLMBudgetExceededError, _estimated_attempt_tokens, quota_guard
from tests.helpers import csrf
from tests.test_investigations_api import runner  # noqa: F401 - fixture: mock LLM, test DB, fresh slot

MESSAGES = [HumanMessage("x" * 400)]  # ~100 prompt tokens
QUOTA_REFUSAL = "Today's free AI quota is nearly used up. Please try again later."


class FakeLLM:
    model_name = "fake"

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)

    def structured(self, schema, messages):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def ok(tokens=1000, attempts=1, reasons=()):
    return StructuredResponse(parsed=None, model="fake", usage=TokenUsage(tokens // 2, tokens // 2, tokens),
                              attempts=attempts, latency_seconds=0.1, retry_reasons=reasons)


def failure(cls, attempts, reasons):
    error = cls("failed")
    error.attempts, error.retry_reasons = attempts, reasons
    return error


@pytest.fixture(autouse=True)
def _no_cooldown():
    quota_guard.reset()
    yield
    quota_guard.reset()


def budgeted(*outcomes, **kwargs):
    events = []
    llm = BudgetedLLM(FakeLLM(*outcomes), token_budget=30_000, deadline=float("inf"), on_usage=lambda r, t: events.append((r, t)), **kwargs)
    return llm, events


def test_retried_attempts_are_charged_even_when_the_call_succeeds():
    per_attempt = _estimated_attempt_tokens(MESSAGES)
    llm, events = budgeted(ok(1000, attempts=2, reasons=("invalid_output(unparseable)",)))
    llm.structured(None, MESSAGES)
    assert events == [(2, 1000 + per_attempt)]
    assert llm.charged_tokens == 1000 + per_attempt and llm.used_tokens == 1000  # report keeps provider numbers


def test_rate_limited_attempts_cost_requests_but_no_tokens():
    llm, events = budgeted(ok(1000, attempts=3, reasons=("rate_limited(wait 1.0s)", "rate_limited(wait 2.0s)")))
    llm.structured(None, MESSAGES)
    assert events == [(3, 1000)]


def test_failed_calls_are_charged_too():
    per_attempt = _estimated_attempt_tokens(MESSAGES)
    llm, events = budgeted(failure(LLMUnavailableError, 3, ("timeout_or_server_error", "timeout_or_server_error", "failed")))
    with pytest.raises(LLMUnavailableError):
        llm.structured(None, MESSAGES)
    assert events == [(3, 3 * per_attempt)] and llm.calls == 0 and llm.attempted_calls == 1


def test_rate_limited_failure_starts_the_cooldown_and_is_recorded():
    llm, events = budgeted(failure(LLMRateLimitedError, 3, ("rate_limited(wait 1.0s)",) * 2 + ("rate_limited",)))
    with pytest.raises(LLMRateLimitedError):
        llm.structured(None, MESSAGES)
    assert events == [(3, 0)] and quota_guard.cooldown_remaining() > 0


def test_the_number_of_llm_calls_per_investigation_is_capped():
    llm, _ = budgeted(ok(), ok(), ok(), max_calls=2)
    llm.structured(None, MESSAGES)
    llm.structured(None, MESSAGES)
    with pytest.raises(LLMBudgetExceededError, match="call limit"):
        llm.structured(None, MESSAGES)


def test_worst_case_reservation_matches_the_configured_limits():
    settings = get_settings()
    assert ledger.worst_case_requests() == settings.investigation_max_llm_calls * 3
    # Even one worst-case investigation must fit, or nothing could ever run.
    assert ledger.worst_case_requests() <= settings.llm_daily_request_limit
    assert ledger.worst_case_tokens() <= settings.llm_daily_token_limit
    # And the limits stay under Groq's free limits for the model (100 requests, 200K tokens per day).
    assert settings.llm_daily_request_limit <= 100 and settings.llm_daily_token_limit <= 200_000


def test_ledger_counts_only_the_last_24_hours(db, engine):
    record = ledger.usage_recorder(sessionmaker(bind=engine), None)
    record(5, 10_000)
    record(2, 3_000)
    db.add(LLMUsage(requests=50, tokens=150_000, created_at=datetime.now(UTC) - timedelta(hours=25)))
    db.commit()
    assert ledger.usage_last_24h(db) == (7, 13_000)


def test_investigation_refused_when_its_worst_case_would_exceed_the_daily_tokens(client, db, runner):
    settings = get_settings()
    db.add(LLMUsage(requests=1, tokens=settings.llm_daily_token_limit - ledger.worst_case_tokens() + 1))
    db.commit()
    client.post("/auth/guest", headers=csrf(client))
    response = client.post("/investigations", data={"scenario_id": "payment-db-pool-exhaustion"}, headers=csrf(client))
    assert response.status_code == 503 and response.headers["Retry-After"] == "3600"
    assert response.json()["detail"] == QUOTA_REFUSAL


def test_investigation_refused_when_its_worst_case_would_exceed_the_daily_requests(client, db, runner):
    settings = get_settings()
    db.add(LLMUsage(requests=settings.llm_daily_request_limit - ledger.worst_case_requests() + 1, tokens=0))
    db.commit()
    client.post("/auth/guest", headers=csrf(client))
    response = client.post("/investigations", data={"scenario_id": "payment-db-pool-exhaustion"}, headers=csrf(client))
    assert response.status_code == 503 and response.json()["detail"] == QUOTA_REFUSAL


def test_investigation_starts_while_the_worst_case_still_fits(client, db, runner):
    """The control case: just under the line, the same request is accepted (so the refusals above
    are caused by the ledger, not by anything else)."""
    settings = get_settings()
    db.add(LLMUsage(requests=settings.llm_daily_request_limit - ledger.worst_case_requests(),
                    tokens=settings.llm_daily_token_limit - ledger.worst_case_tokens()))
    db.commit()
    client.post("/auth/guest", headers=csrf(client))
    response = client.post("/investigations", data={"scenario_id": "payment-db-pool-exhaustion"}, headers=csrf(client))
    assert response.status_code == 202


# ---------- Cooldown after a provider rate limit (daily limits carry long retry-after values) ----------

def test_cooldown_follows_a_long_provider_retry_after_capped_at_one_hour():
    from app.llm.budget import MAX_RATE_LIMIT_COOLDOWN_SECONDS, RATE_LIMIT_COOLDOWN_SECONDS, cooldown_for

    assert cooldown_for(None) == RATE_LIMIT_COOLDOWN_SECONDS
    assert cooldown_for(3.0) == RATE_LIMIT_COOLDOWN_SECONDS  # short waits keep the 60 s minimum
    assert cooldown_for(1200.0) == 1200.0
    assert cooldown_for(86_400.0) == MAX_RATE_LIMIT_COOLDOWN_SECONDS


def test_daily_limit_refusal_sets_a_long_cooldown():
    error = failure(LLMRateLimitedError, 1, ("rate_limited",))
    error.retry_after = 1800.0
    llm, _ = budgeted(error)
    with pytest.raises(LLMRateLimitedError):
        llm.structured(None, MESSAGES)
    assert 1790 < quota_guard.cooldown_remaining() <= 1800


def test_long_cooldown_is_explained_honestly_to_the_user(client, runner):
    quota_guard.note_rate_limited(1800.0)
    client.post("/auth/guest", headers=csrf(client))
    response = client.post("/investigations", data={"scenario_id": "payment-db-pool-exhaustion"}, headers=csrf(client))
    assert response.status_code == 503
    assert response.json()["detail"] == "The free AI quota is temporarily used up. Please try again in about 30 minutes."
    assert 1790 < int(response.headers["Retry-After"]) <= 1801
