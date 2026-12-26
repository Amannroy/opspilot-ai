"""Real LLM client: Groq through LangChain's ChatGroq, with strict structured output.

Retries are handled HERE (the SDK's own retries are switched off) so they are bounded,
visible and testable:
- invalid/unparseable output ........ 1 retry (also malformed tool calls: tool_use_failed)
- rate limit (429) .................. wait for `retry-after` if it is at most LLM_MAX_RATE_LIMIT_WAIT_SECONDS
                                       (default 60 s: the free plan's per-minute token window), up to 3 attempts
- timeout / network / 5xx ........... short backoff, up to 3 attempts
- bad key / permission / bad request  no retry (fails immediately with a clear message)
"""

import logging
import time
from collections.abc import Callable
from typing import Any

import groq
from langchain_core.messages import AIMessage, BaseMessage
from langchain_groq import ChatGroq

from app.core.config import get_settings
from app.llm.base import (
    LLMError,
    LLMConfigError,
    LLMInvalidOutputError,
    LLMRateLimitedError,
    LLMUnavailableError,
    ProposedToolCall,
    StructuredResponse,
    T,
    TokenUsage,
    ToolStepResponse,
)

logger = logging.getLogger("opspilot.llm")

MAX_ATTEMPTS = 3
MAX_INVALID_OUTPUT_RETRIES = 1
BACKOFF_SECONDS = (1.0, 2.0)


def _retry_after_seconds(error: groq.APIStatusError) -> float | None:
    try:
        return float(error.response.headers.get("retry-after", ""))
    except (TypeError, ValueError):
        return None


class GroqLLMClient:
    def __init__(self, sleep: Callable[[float], None] = time.sleep) -> None:
        settings = get_settings()
        if settings.groq_api_key is None:
            raise LLMConfigError("GROQ_API_KEY is not configured. Add it to your local .env file.")
        self.model_name = settings.groq_model
        self._max_rate_limit_wait = settings.llm_max_rate_limit_wait_seconds
        self._sleep = sleep  # injectable so tests do not really wait
        self._chat = ChatGroq(
            model=settings.groq_model,
            api_key=settings.groq_api_key,  # SecretStr: never printed in logs or reprs
            temperature=0,  # most deterministic output for analysis tasks
            max_tokens=settings.llm_max_output_tokens,
            request_timeout=settings.llm_timeout_seconds,
            max_retries=0,  # we retry ourselves, see module docstring
            reasoning_effort=settings.llm_reasoning_effort,
            reasoning_format="hidden",  # do not return the model's internal reasoning text
        )

    def _invoke(self, schema: type[T], messages: list[BaseMessage]) -> dict[str, Any]:
        """One API call. Returns {"raw": AIMessage, "parsed": model | None, "parsing_error": ...}."""
        runnable = self._chat.with_structured_output(schema, method="json_schema", strict=True, include_raw=True)
        return runnable.invoke(messages)

    def structured(self, schema: type[T], messages: list[BaseMessage]) -> StructuredResponse[T]:
        def extract(result: dict[str, Any]) -> tuple[Any, Any]:
            parsed = result.get("parsed")
            if result.get("parsing_error") is not None or parsed is None:
                raise _InvalidOutput("invalid_output(unparseable)")
            return parsed, result.get("raw")

        parsed, raw, attempts, reasons, latency = self._with_retries(lambda: self._invoke(schema, messages), extract)
        return StructuredResponse(
            parsed=parsed, model=self.model_name, usage=_usage(raw), attempts=attempts,
            latency_seconds=latency, retry_reasons=reasons,
        )

    def tool_step(self, messages: list[BaseMessage], tools: list[dict]) -> ToolStepResponse:
        """One tool-calling turn. Groq does not allow strict structured output in the same request,
        so the final diagnostic summary is a separate `structured()` call."""

        def call() -> AIMessage:
            # parallel_tool_calls=False: gpt-oss models on Groq do not support parallel calls.
            return self._chat.bind_tools(tools, tool_choice="auto", parallel_tool_calls=False).invoke(messages)

        def extract(message: AIMessage) -> tuple[Any, Any]:
            calls = [ProposedToolCall(id=c["id"], name=c["name"], arguments=dict(c.get("args") or {})) for c in message.tool_calls]
            calls += [
                ProposedToolCall(id=c.get("id") or f"invalid_{i}", name=str(c.get("name") or ""), arguments=None,
                                 error="arguments were not valid JSON")
                for i, c in enumerate(message.invalid_tool_calls)
            ]
            return tuple(calls), message

        calls, message, attempts, reasons, latency = self._with_retries(call, extract)
        return ToolStepResponse(
            message=message, tool_calls=calls, model=self.model_name, usage=_usage(message),
            attempts=attempts, latency_seconds=latency, retry_reasons=reasons,
        )

    def _with_retries(self, call: Callable[[], Any], extract: Callable[[Any], tuple[Any, Any]]):
        """Run `call` with bounded retries. Returns (value, raw message, attempts, retry reasons, latency)."""
        started = time.perf_counter()
        invalid_outputs = 0
        reasons: list[str] = []

        def retry(reason: str) -> None:
            reasons.append(reason)
            # Only the category is logged: never prompts, outputs or keys.
            logger.warning("llm retry", extra={"model": self.model_name, "attempt": len(reasons), "reason": reason})

        attempt = 0
        try:
            for attempt in range(1, MAX_ATTEMPTS + 1):
                last_attempt = attempt == MAX_ATTEMPTS
                try:
                    value, raw = extract(call())
                except _InvalidOutput as invalid:
                    if invalid_outputs < MAX_INVALID_OUTPUT_RETRIES and not last_attempt:
                        invalid_outputs += 1
                        retry(str(invalid))
                        continue
                    raise LLMInvalidOutputError("The model returned output that did not match the required format.") from None
                except groq.RateLimitError as error:
                    wait = _retry_after_seconds(error) or BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS)) - 1]
                    if last_attempt or wait > self._max_rate_limit_wait:
                        limited = LLMRateLimitedError("The free LLM quota is temporarily used up. Please try again later.")
                        limited.retry_after = _retry_after_seconds(error)  # None when the provider gave none
                        raise limited from None
                    retry(f"rate_limited(wait {wait:.1f}s)")
                    self._sleep(wait)
                    continue
                except (groq.APITimeoutError, groq.APIConnectionError, groq.InternalServerError):
                    if last_attempt:
                        raise LLMUnavailableError("The LLM provider did not respond in time. Please try again.") from None
                    retry("timeout_or_server_error")
                    self._sleep(BACKOFF_SECONDS[attempt - 1])
                    continue
                except (groq.AuthenticationError, groq.PermissionDeniedError):
                    raise LLMConfigError("The Groq API key was rejected. Check GROQ_API_KEY.") from None
                except groq.NotFoundError:
                    raise LLMConfigError(f"Model '{self.model_name}' is not available on Groq. Check GROQ_MODEL.") from None
                except groq.BadRequestError as error:
                    # json_validate_failed: strict schema output rejected; tool_use_failed: malformed tool call.
                    kind = next((k for k in ("json_validate_failed", "tool_use_failed") if k in str(error)), None)
                    if kind and invalid_outputs < MAX_INVALID_OUTPUT_RETRIES and not last_attempt:
                        invalid_outputs += 1
                        retry(f"invalid_output({'schema_rejected_by_provider' if kind == 'json_validate_failed' else kind})")
                        continue
                    if kind:
                        raise LLMInvalidOutputError("The model returned output that did not match the required format.") from None
                    raise LLMConfigError("The LLM request was rejected as invalid.") from None
                return value, raw, attempt, tuple(reasons), round(time.perf_counter() - started, 2)
        except LLMError as error:
            # Accounting (the daily ledger) must know how many provider requests a FAILED call
            # sent, and why: rate-limited attempts were not processed, the others may have used tokens.
            error.attempts = attempt
            error.retry_reasons = (*reasons, "rate_limited" if isinstance(error, LLMRateLimitedError) else "failed")
            raise
        raise LLMUnavailableError("The LLM request failed after several attempts.")  # pragma: no cover


class _InvalidOutput(Exception):
    """Internal: the provider answered, but the output was unusable (retried once)."""


def _usage(raw: Any) -> TokenUsage:
    usage = getattr(raw, "usage_metadata", None) or {}
    return TokenUsage(
        input_tokens=usage.get("input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
        total_tokens=usage.get("total_tokens", 0),
    )
