"""Real LLM client: Groq through LangChain's ChatGroq, with strict structured output.

Retries are handled HERE (the SDK's own retries are switched off) so they are bounded,
visible and testable:
- invalid/unparseable output ........ 1 retry
- rate limit (429) .................. wait for `retry-after` if it is short, up to 3 attempts
- timeout / network / 5xx ........... short backoff, up to 3 attempts
- bad key / permission / bad request  no retry (fails immediately with a clear message)
"""

import logging
import time
from collections.abc import Callable
from typing import Any

import groq
from langchain_core.messages import BaseMessage
from langchain_groq import ChatGroq

from app.core.config import get_settings
from app.llm.base import (
    LLMConfigError,
    LLMInvalidOutputError,
    LLMRateLimitedError,
    LLMUnavailableError,
    StructuredResponse,
    T,
    TokenUsage,
)

logger = logging.getLogger("opspilot.llm")

MAX_ATTEMPTS = 3
MAX_INVALID_OUTPUT_RETRIES = 1
MAX_RATE_LIMIT_WAIT_SECONDS = 20.0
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
        started = time.perf_counter()
        invalid_outputs = 0
        reasons: list[str] = []

        def retry(reason: str) -> None:
            reasons.append(reason)
            # Only the category is logged: never prompts, outputs or keys.
            logger.warning("llm retry", extra={"model": self.model_name, "attempt": len(reasons), "reason": reason})
        for attempt in range(1, MAX_ATTEMPTS + 1):
            last_attempt = attempt == MAX_ATTEMPTS
            try:
                result = self._invoke(schema, messages)
            except groq.RateLimitError as error:
                wait = _retry_after_seconds(error) or BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS)) - 1]
                if last_attempt or wait > MAX_RATE_LIMIT_WAIT_SECONDS:
                    raise LLMRateLimitedError("The free LLM quota is temporarily used up. Please try again later.") from None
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
                # Strict mode: Groq rejects output that breaks the schema with json_validate_failed.
                if "json_validate_failed" in str(error) and invalid_outputs < MAX_INVALID_OUTPUT_RETRIES and not last_attempt:
                    invalid_outputs += 1
                    retry("invalid_output(schema_rejected_by_provider)")
                    continue
                if "json_validate_failed" in str(error):
                    raise LLMInvalidOutputError("The model returned output that did not match the required format.") from None
                raise LLMConfigError("The LLM request was rejected as invalid.") from None

            parsed = result.get("parsed")
            if result.get("parsing_error") is not None or parsed is None:
                if invalid_outputs < MAX_INVALID_OUTPUT_RETRIES and not last_attempt:
                    invalid_outputs += 1
                    retry("invalid_output(unparseable)")
                    continue
                raise LLMInvalidOutputError("The model returned output that did not match the required format.")

            usage = getattr(result.get("raw"), "usage_metadata", None) or {}
            return StructuredResponse(
                parsed=parsed,
                model=self.model_name,
                usage=TokenUsage(
                    input_tokens=usage.get("input_tokens", 0),
                    output_tokens=usage.get("output_tokens", 0),
                    total_tokens=usage.get("total_tokens", 0),
                ),
                attempts=attempt,
                latency_seconds=round(time.perf_counter() - started, 2),
                retry_reasons=tuple(reasons),
            )
        raise LLMUnavailableError("The LLM request failed after several attempts.")  # pragma: no cover
