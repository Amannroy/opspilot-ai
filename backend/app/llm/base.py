"""The small interface every LLM client implements, plus shared types and errors.

Agents depend on this interface, not on Groq directly. That gives us:
- a MockLLMClient for fast, free, deterministic tests and CI,
- the option to switch provider later by writing one new class.
"""

from dataclasses import dataclass
from typing import Generic, Protocol, TypeVar

from langchain_core.messages import AIMessage, BaseMessage
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0  # for reasoning models this includes hidden reasoning tokens
    total_tokens: int = 0


@dataclass(frozen=True)
class StructuredResponse(Generic[T]):
    parsed: T  # already validated against the Pydantic schema
    model: str
    usage: TokenUsage
    attempts: int  # how many API calls it took (1 = no retries)
    latency_seconds: float
    retry_reasons: tuple[str, ...] = ()  # e.g. ("rate_limited(wait 3.0s)", "invalid_output")


@dataclass(frozen=True)
class ProposedToolCall:
    """A tool call the MODEL PROPOSED. Nothing runs until our code has validated it."""

    id: str
    name: str
    arguments: dict | None  # None when the model produced arguments that are not valid JSON
    error: str | None = None


@dataclass(frozen=True)
class ToolStepResponse:
    message: AIMessage  # the assistant message, to append to the conversation history
    tool_calls: tuple[ProposedToolCall, ...]  # empty = the model chose to stop calling tools
    model: str
    usage: TokenUsage
    attempts: int
    latency_seconds: float
    retry_reasons: tuple[str, ...] = ()


class LLMClient(Protocol):
    model_name: str

    def tool_step(self, messages: list[BaseMessage], tools: list[dict]) -> ToolStepResponse:
        """One tool-calling turn: the model may propose calls to the given tools (OpenAI format)."""
        ...

    def structured(self, schema: type[T], messages: list[BaseMessage]) -> StructuredResponse[T]:
        """Send messages and return output parsed into `schema`, or raise an LLMError."""
        ...


# ---------- Errors (messages are safe to show to users: no keys, no prompts) ----------


class LLMError(Exception):
    """Base class for all LLM failures."""

    attempts: int = 1  # provider requests sent before failing (set by the real client)
    retry_reasons: tuple[str, ...] = ()  # one entry per attempt, e.g. ("rate_limited(...)", "failed")
    retry_after: float | None = None  # provider's retry-after on a final rate limit (daily limits: hours)


class LLMConfigError(LLMError):
    """Missing/invalid API key or model. Retrying will not help."""


class LLMRateLimitedError(LLMError):
    """Provider quota exhausted (HTTP 429) and the wait was too long or retries ran out."""


class LLMUnavailableError(LLMError):
    """Timeout, network failure or provider server error after bounded retries."""


class LLMInvalidOutputError(LLMError):
    """The model's output did not match the required schema, even after a retry."""
