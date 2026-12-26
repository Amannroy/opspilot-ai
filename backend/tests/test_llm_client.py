"""LLM client behaviour: bounded retries, error mapping, missing key. No network calls."""

import groq
import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agents.schemas import LogAnalysis
from app.core.config import Settings
from app.llm import get_llm_client
from app.llm import groq_client as groq_module
from app.llm.base import LLMConfigError, LLMInvalidOutputError, LLMRateLimitedError, LLMUnavailableError
from app.llm.mock import MockLLMClient

REQUEST = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
VALID = LogAnalysis(
    summary="ok", observations=[], hypotheses=[], missing_information=[], suspicious_lines=[], evidence_sufficient=False
)
GOOD_RESULT = {
    "raw": AIMessage("", usage_metadata={"input_tokens": 900, "output_tokens": 300, "total_tokens": 1200}),
    "parsed": VALID,
    "parsing_error": None,
}


def status_error(cls, code: int, message: str = "error", headers: dict | None = None):
    return cls(message, response=httpx.Response(code, headers=headers or {}, request=REQUEST), body=None)


@pytest.fixture
def client(monkeypatch):
    """A GroqLLMClient whose API call (_invoke) is replaced by a scripted sequence."""
    settings = Settings(groq_api_key="test-key-not-real", groq_model="openai/gpt-oss-120b")
    monkeypatch.setattr(groq_module, "get_settings", lambda: settings)
    sleeps: list[float] = []
    instance = groq_module.GroqLLMClient(sleep=sleeps.append)
    instance.sleeps = sleeps

    def script(*outcomes):
        queue = list(outcomes)
        instance.calls = 0

        def fake_invoke(schema, messages):
            instance.calls += 1
            outcome = queue.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(instance, "_invoke", fake_invoke)

    instance.script = script
    return instance


MESSAGES = [HumanMessage("hi")]


def test_success_returns_parsed_output_and_token_usage(client):
    client.script(GOOD_RESULT)
    response = client.structured(LogAnalysis, MESSAGES)
    assert response.parsed == VALID
    assert (response.usage.input_tokens, response.usage.output_tokens, response.usage.total_tokens) == (900, 300, 1200)
    assert response.attempts == 1 and client.sleeps == []


def test_rate_limit_waits_for_retry_after_then_succeeds(client):
    client.script(status_error(groq.RateLimitError, 429, headers={"retry-after": "3"}), GOOD_RESULT)
    response = client.structured(LogAnalysis, MESSAGES)
    assert response.attempts == 2
    assert client.sleeps == [3.0]
    assert response.retry_reasons == ("rate_limited(wait 3.0s)",)


def test_rate_limit_with_long_wait_fails_fast(client):
    client.script(status_error(groq.RateLimitError, 429, headers={"retry-after": "3600"}))
    with pytest.raises(LLMRateLimitedError):
        client.structured(LogAnalysis, MESSAGES)
    assert client.calls == 1 and client.sleeps == []


def test_final_rate_limit_carries_the_provider_retry_after(client):
    client.script(status_error(groq.RateLimitError, 429, headers={"retry-after": "5400"}))
    with pytest.raises(LLMRateLimitedError) as limited:
        client.structured(LogAnalysis, MESSAGES)
    assert limited.value.retry_after == 5400.0 and client.sleeps == []  # not waited for: far above the maximum


def test_repeated_rate_limits_stop_after_max_attempts(client):
    client.script(*[status_error(groq.RateLimitError, 429, headers={"retry-after": "1"})] * 3)
    with pytest.raises(LLMRateLimitedError):
        client.structured(LogAnalysis, MESSAGES)
    assert client.calls == groq_module.MAX_ATTEMPTS


def test_timeouts_retry_with_backoff_then_give_up(client):
    client.script(groq.APITimeoutError(request=REQUEST), groq.APIConnectionError(request=REQUEST), status_error(groq.InternalServerError, 503))
    with pytest.raises(LLMUnavailableError):
        client.structured(LogAnalysis, MESSAGES)
    assert client.calls == 3 and client.sleeps == [1.0, 2.0]


def test_failed_calls_report_attempts_and_reasons_for_the_daily_ledger(client):
    client.script(groq.APITimeoutError(request=REQUEST), groq.APIConnectionError(request=REQUEST), status_error(groq.InternalServerError, 503))
    with pytest.raises(LLMUnavailableError) as failed:
        client.structured(LogAnalysis, MESSAGES)
    assert failed.value.attempts == 3
    assert failed.value.retry_reasons == ("timeout_or_server_error", "timeout_or_server_error", "failed")
    client.script(*[status_error(groq.RateLimitError, 429, headers={"retry-after": "1"})] * 3)
    with pytest.raises(LLMRateLimitedError) as limited:
        client.structured(LogAnalysis, MESSAGES)
    assert limited.value.attempts == 3 and limited.value.retry_reasons[-1] == "rate_limited"


def test_timeout_then_success(client):
    client.script(groq.APITimeoutError(request=REQUEST), GOOD_RESULT)
    assert client.structured(LogAnalysis, MESSAGES).attempts == 2


def test_invalid_output_is_retried_once_then_fails(client):
    bad = {"raw": AIMessage("{}"), "parsed": None, "parsing_error": ValueError("bad json")}
    client.script(bad, bad)
    with pytest.raises(LLMInvalidOutputError):
        client.structured(LogAnalysis, MESSAGES)
    assert client.calls == 2


def test_invalid_output_then_valid_output_succeeds(client):
    bad = {"raw": AIMessage("{}"), "parsed": None, "parsing_error": ValueError("bad json")}
    client.script(bad, GOOD_RESULT)
    response = client.structured(LogAnalysis, MESSAGES)
    assert response.attempts == 2
    assert response.retry_reasons == ("invalid_output(unparseable)",)


def test_retry_logs_contain_only_the_reason_category(client, caplog):
    import logging

    caplog.set_level(logging.WARNING, logger="opspilot.llm")
    client.script(groq.APITimeoutError(request=REQUEST), GOOD_RESULT)
    client.structured(LogAnalysis, [HumanMessage("SECRET PROMPT CONTENT")])
    record = caplog.records[-1]
    assert record.reason == "timeout_or_server_error"
    assert "SECRET PROMPT CONTENT" not in f"{record.getMessage()} {record.__dict__}"


def test_strict_schema_violation_from_groq_is_treated_as_invalid_output(client):
    violation = status_error(groq.BadRequestError, 400, message="Error code: 400 - json_validate_failed")
    client.script(violation, violation)
    with pytest.raises(LLMInvalidOutputError):
        client.structured(LogAnalysis, MESSAGES)
    assert client.calls == 2


@pytest.mark.parametrize(
    "error",
    [
        status_error(groq.AuthenticationError, 401),
        status_error(groq.PermissionDeniedError, 403),
        status_error(groq.NotFoundError, 404),
        status_error(groq.BadRequestError, 400, message="context_length_exceeded"),
    ],
)
def test_configuration_errors_are_not_retried(client, error):
    client.script(error)
    with pytest.raises(LLMConfigError):
        client.structured(LogAnalysis, MESSAGES)
    assert client.calls == 1


def test_error_messages_never_contain_the_api_key(client):
    client.script(status_error(groq.AuthenticationError, 401, message="invalid key test-key-not-real"))
    with pytest.raises(LLMConfigError) as error:
        client.structured(LogAnalysis, MESSAGES)
    assert "test-key-not-real" not in str(error.value)


def test_missing_api_key_gives_clear_error(monkeypatch):
    monkeypatch.setattr(groq_module, "get_settings", lambda: Settings(groq_api_key=None))
    with pytest.raises(LLMConfigError, match="GROQ_API_KEY is not configured"):
        get_llm_client()


@pytest.mark.parametrize("placeholder", ["", "   ", "replace-with-your-groq-key"])
def test_placeholder_key_counts_as_missing(placeholder):
    assert Settings(groq_api_key=placeholder).groq_api_key is None


def test_api_key_is_hidden_in_settings_repr():
    assert "test-key-not-real" not in repr(Settings(groq_api_key="test-key-not-real"))


# ---------- Mock client ----------


def test_mock_validates_output_against_schema():
    mock = MockLLMClient([{"summary": "missing fields"}])
    with pytest.raises(LLMInvalidOutputError):
        mock.structured(LogAnalysis, MESSAGES)


def test_mock_records_prompts_and_raises_queued_errors():
    mock = MockLLMClient([LLMUnavailableError("down")])
    with pytest.raises(LLMUnavailableError):
        mock.structured(LogAnalysis, [HumanMessage("hello prompt")])
    assert "hello prompt" in mock.prompt_text()


# ---------- Tool-calling step (Phase 6) ----------


class _FakeChat:
    """Stands in for ChatGroq: bind_tools(...).invoke(...) returns scripted outcomes."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.bound = []

    def bind_tools(self, tools, **kwargs):
        self.bound.append((tools, kwargs))
        return self

    def invoke(self, messages):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


TOOLS = [{"type": "function", "function": {"name": "check_api_health", "parameters": {"type": "object", "properties": {}}}}]


def tool_message(calls=(), invalid=()):
    return AIMessage(
        "", tool_calls=list(calls), invalid_tool_calls=list(invalid),
        usage_metadata={"input_tokens": 500, "output_tokens": 40, "total_tokens": 540},
    )


def test_tool_step_returns_proposed_calls_without_executing_anything(client):
    client._chat = _FakeChat([tool_message([{"id": "c1", "name": "check_api_health", "args": {"service": "payment-service"}}])])
    step = client.tool_step(MESSAGES, TOOLS)
    assert [(c.id, c.name, c.arguments) for c in step.tool_calls] == [("c1", "check_api_health", {"service": "payment-service"})]
    assert step.usage.total_tokens == 540 and step.attempts == 1
    tools, kwargs = client._chat.bound[0]
    assert tools == TOOLS and kwargs == {"tool_choice": "auto", "parallel_tool_calls": False}


def test_tool_step_reports_malformed_arguments_as_none(client):
    client._chat = _FakeChat([tool_message(invalid=[{"id": "c2", "name": "check_api_health", "args": "{not json", "error": "x"}])])
    step = client.tool_step(MESSAGES, TOOLS)
    assert step.tool_calls[0].arguments is None and step.tool_calls[0].error


def test_tool_step_with_no_calls_means_the_model_stopped(client):
    client._chat = _FakeChat([tool_message()])
    assert client.tool_step(MESSAGES, TOOLS).tool_calls == ()


def test_tool_step_retries_rate_limits_and_tool_use_failed_once(client):
    client._chat = _FakeChat([
        status_error(groq.RateLimitError, 429, headers={"retry-after": "2"}),
        status_error(groq.BadRequestError, 400, "tool_use_failed: bad call"),
        tool_message(),
    ])
    step = client.tool_step(MESSAGES, TOOLS)
    assert step.attempts == 3 and client.sleeps == [2.0]
    assert step.retry_reasons == ("rate_limited(wait 2.0s)", "invalid_output(tool_use_failed)")


def test_tool_step_gives_up_after_repeated_tool_use_failed(client):
    client._chat = _FakeChat([status_error(groq.BadRequestError, 400, "tool_use_failed")] * 2)
    with pytest.raises(LLMInvalidOutputError):
        client.tool_step(MESSAGES, TOOLS)
