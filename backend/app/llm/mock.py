"""A fake LLM for automated tests and CI: free, instant and deterministic.

Give it a queue of responses. Each response can be:
- a Pydantic object or dict  -> returned as the model's (validated) output
- an exception instance      -> raised, to simulate rate limits, timeouts, etc.
- a callable(messages)       -> computed from the prompt it received

It records every prompt it receives, so tests can check exactly what an agent sent
(for example: no answer keys, logs wrapped as untrusted data, no raw secrets).

IMPORTANT: passing tests with this mock proves our code handles responses correctly.
It says NOTHING about how accurate a real model is. That is measured separately.
"""

from collections.abc import Callable
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage
from pydantic import ValidationError

from app.llm.base import LLMInvalidOutputError, ProposedToolCall, StructuredResponse, T, TokenUsage, ToolStepResponse

MockResponse = Any | Exception | Callable[[list[BaseMessage]], Any]


class MockLLMClient:
    def __init__(
        self, responses: list[MockResponse], model_name: str = "mock-llm", tool_steps: list[MockResponse] | None = None
    ) -> None:
        self._responses = list(responses)
        self._tool_steps = list(tool_steps or [])
        self.model_name = model_name
        self.calls: list[list[BaseMessage]] = []
        self.tool_calls_made: list[tuple[list[BaseMessage], list[dict]]] = []  # (messages, tools offered)

    def tool_step(self, messages: list[BaseMessage], tools: list[dict]) -> ToolStepResponse:
        """Queue items: a list of {"name", "args"} dicts (args None = malformed JSON), [] to stop,
        an exception to raise, or a callable(messages, tools) returning one of those."""
        self.tool_calls_made.append((list(messages), tools))
        if not self._tool_steps:
            raise AssertionError("MockLLMClient received more tool steps than queued")
        step = self._tool_steps.pop(0)
        if callable(step) and not isinstance(step, type):
            step = step(messages, tools)
        if isinstance(step, Exception):
            raise step
        n = len(self.tool_calls_made)
        calls = tuple(
            ProposedToolCall(
                id=f"call_{n}_{i}", name=c["name"], arguments=c.get("args"),
                error=None if c.get("args") is not None else "arguments were not valid JSON",
            )
            for i, c in enumerate(step)
        )
        message = AIMessage(
            content="",
            tool_calls=[{"id": c.id, "name": c.name, "args": c.arguments or {}, "type": "tool_call"} for c in calls],
        )
        return ToolStepResponse(
            message=message, tool_calls=calls, model=self.model_name, usage=TokenUsage(80, 20, 100),
            attempts=1, latency_seconds=0.0,
        )

    def structured(self, schema: type[T], messages: list[BaseMessage]) -> StructuredResponse[T]:
        self.calls.append(messages)
        if not self._responses:
            raise AssertionError("MockLLMClient received more calls than queued responses")
        response = self._responses.pop(0)
        if callable(response) and not isinstance(response, type):
            response = response(messages)
        if isinstance(response, Exception):
            raise response
        try:
            parsed = response if isinstance(response, schema) else schema.model_validate(response)
        except ValidationError:
            raise LLMInvalidOutputError("The model returned output that did not match the required format.") from None
        return StructuredResponse(
            parsed=parsed, model=self.model_name, usage=TokenUsage(100, 50, 150), attempts=1, latency_seconds=0.0
        )

    def prompt_text(self, call_index: int = -1) -> str:
        """All message contents of one recorded call, joined (handy for assertions)."""
        return "\n".join(str(m.content) for m in self.calls[call_index])
