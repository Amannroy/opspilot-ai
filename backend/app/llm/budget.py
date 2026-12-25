"""Per-investigation LLM budget + global free-quota protection, enforced at ONE place.

`BudgetedLLM` wraps the real client for a single investigation:
- before every call: refuse if the investigation's token budget or deadline is used up
  (raises LLMBudgetExceededError, an LLMError, so every agent already handles it safely);
- after every call: add the provider-reported token usage.

`quota_guard` is process-wide: when the provider says "rate limited" even after our bounded
retries, new investigations are refused for a short cooldown instead of piling more requests
onto an exhausted free quota.
"""

import threading
import time
from collections.abc import Callable

from langchain_core.messages import BaseMessage

from app.llm.base import LLMClient, LLMError, LLMRateLimitedError, StructuredResponse, T, ToolStepResponse

RATE_LIMIT_COOLDOWN_SECONDS = 60.0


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


class BudgetedLLM:
    def __init__(self, inner: LLMClient, token_budget: int, deadline: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.inner = inner
        self.model_name = inner.model_name
        self.token_budget = token_budget
        self.deadline = deadline  # absolute time on `clock`
        self._clock = clock
        self.used_tokens = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.calls = 0

    def remaining_tokens(self) -> int:
        return max(0, self.token_budget - self.used_tokens)

    def remaining_seconds(self) -> float:
        return self.deadline - self._clock()

    def _check(self) -> None:
        if self.used_tokens >= self.token_budget:
            raise LLMBudgetExceededError(f"The investigation's token budget ({self.token_budget}) was used up.")
        if self._clock() >= self.deadline:
            raise LLMBudgetExceededError("The investigation's time limit was reached.")

    def _account(self, usage) -> None:  # noqa: ANN001
        self.calls += 1
        self.used_tokens += usage.total_tokens
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens

    def structured(self, schema: type[T], messages: list[BaseMessage]) -> StructuredResponse[T]:
        self._check()
        try:
            response = self.inner.structured(schema, messages)
        except LLMRateLimitedError:
            quota_guard.note_rate_limited()
            raise
        self._account(response.usage)
        return response

    def tool_step(self, messages: list[BaseMessage], tools: list[dict]) -> ToolStepResponse:
        self._check()
        try:
            response = self.inner.tool_step(messages, tools)
        except LLMRateLimitedError:
            quota_guard.note_rate_limited()
            raise
        self._account(response.usage)
        return response
