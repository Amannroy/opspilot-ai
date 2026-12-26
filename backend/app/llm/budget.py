"""Per-investigation LLM budget + global free-quota protection, enforced at ONE place.

`BudgetedLLM` wraps the real client for a single investigation:
- before every call: refuse if the investigation's token budget or deadline is used up
  (raises LLMBudgetExceededError, an LLMError, so every agent already handles it safely);
- after every call: add the provider-reported token usage.

`quota_guard` is process-wide: when the provider says "rate limited" even after our bounded
retries, new investigations are refused for a short cooldown instead of piling more requests
onto an exhausted free quota.
"""

import json
import threading
import time
from collections.abc import Callable

from langchain_core.messages import BaseMessage

from app.llm.base import LLMClient, LLMError, LLMRateLimitedError, StructuredResponse, T, ToolStepResponse

RATE_LIMIT_COOLDOWN_SECONDS = 60.0
# A daily-limit refusal carries a retry-after of minutes to hours. The cooldown follows it (capped),
# so new investigations are refused up front instead of each one burning calls into a fallback
# report (observed in the production audit when the Groq organization's daily requests ran out).
MAX_RATE_LIMIT_COOLDOWN_SECONDS = 3600.0


def cooldown_for(retry_after: float | None) -> float:
    return min(MAX_RATE_LIMIT_COOLDOWN_SECONDS, max(RATE_LIMIT_COOLDOWN_SECONDS, retry_after or 0.0))


class LLMBudgetExceededError(LLMError):
    """This investigation used its token or time budget; no further LLM calls are made."""


class QuotaGuard:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._cooldown_until = 0.0

    def note_rate_limited(self, seconds: float = RATE_LIMIT_COOLDOWN_SECONDS) -> None:
        with self._lock:
            self._cooldown_until = max(self._cooldown_until, self._clock() + seconds)

    def cooldown_remaining(self) -> float:
        with self._lock:
            return max(0.0, self._cooldown_until - self._clock())

    def reset(self) -> None:
        with self._lock:
            self._cooldown_until = 0.0


quota_guard = QuotaGuard()


def _estimated_attempt_tokens(messages: list[BaseMessage], tools: list[dict] | None = None) -> int:
    """Conservative cost of one provider attempt whose usage was not reported (a failed or
    rejected attempt): the prompt (~4 characters per token) plus the maximum output."""
    from app.core.config import get_settings

    chars = sum(len(str(m.content)) for m in messages) + len(json.dumps(tools or []))
    return chars // 4 + get_settings().llm_max_output_tokens


def _unreported_attempt_tokens(reasons: tuple[str, ...], per_attempt: int) -> int:
    # Rate-limited attempts were refused before processing, so they cost requests, not tokens.
    return sum(0 if reason.startswith("rate_limited") else per_attempt for reason in reasons)


class BudgetedLLM:
    def __init__(
        self,
        inner: LLMClient,
        token_budget: int,
        deadline: float,
        clock: Callable[[], float] = time.monotonic,
        max_calls: int | None = None,
        on_usage: Callable[[int, int], None] | None = None,
    ) -> None:
        self.inner = inner
        self.model_name = inner.model_name
        self.token_budget = token_budget
        self.deadline = deadline  # absolute time on `clock`
        self._clock = clock
        self.max_calls = max_calls  # LLM calls per investigation (each up to MAX_ATTEMPTS requests)
        self.on_usage = on_usage  # (requests, tokens) per call, for the daily ledger
        # Provider-reported usage of successful calls (shown in the report):
        self.used_tokens = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.calls = 0
        # What the budget enforces: reported usage PLUS estimates for failed/retried attempts.
        self.charged_tokens = 0
        self.attempted_calls = 0
        self.requests = 0

    def remaining_tokens(self) -> int:
        return max(0, self.token_budget - self.charged_tokens)

    def remaining_seconds(self) -> float:
        return self.deadline - self._clock()

    def _check(self) -> None:
        if self.max_calls is not None and self.attempted_calls >= self.max_calls:
            raise LLMBudgetExceededError(f"The investigation's LLM call limit ({self.max_calls}) was reached.")
        if self.charged_tokens >= self.token_budget:
            raise LLMBudgetExceededError(f"The investigation's token budget ({self.token_budget}) was used up.")
        if self._clock() >= self.deadline:
            raise LLMBudgetExceededError("The investigation's time limit was reached.")

    def _charge(self, requests: int, tokens: int) -> None:
        self.attempted_calls += 1
        self.requests += requests
        self.charged_tokens += tokens
        if self.on_usage is not None:
            self.on_usage(requests, tokens)

    def _call(self, invoke: Callable[[], StructuredResponse | ToolStepResponse], per_attempt: int):  # noqa: ANN202
        self._check()
        try:
            response = invoke()
        except LLMError as error:
            if isinstance(error, LLMRateLimitedError):
                quota_guard.note_rate_limited(cooldown_for(error.retry_after))
            self._charge(error.attempts, _unreported_attempt_tokens(error.retry_reasons, per_attempt))
            raise
        usage = response.usage
        self.calls += 1
        self.used_tokens += usage.total_tokens
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens
        # Earlier attempts of a successful call (retry_reasons) used tokens that were not reported.
        self._charge(response.attempts, usage.total_tokens + _unreported_attempt_tokens(response.retry_reasons, per_attempt))
        return response

    def structured(self, schema: type[T], messages: list[BaseMessage]) -> StructuredResponse[T]:
        return self._call(lambda: self.inner.structured(schema, messages), _estimated_attempt_tokens(messages))

    def tool_step(self, messages: list[BaseMessage], tools: list[dict]) -> ToolStepResponse:
        return self._call(lambda: self.inner.tool_step(messages, tools), _estimated_attempt_tokens(messages, tools))
