"""Structured output schemas for the agents.

The LLM must answer in exactly this shape (Groq strict JSON-schema mode enforces it while
the text is generated, and Pydantic validates it again on our side).

Strict-mode rules: every field is required and no extra fields are allowed. Empty lists
are fine. Limits such as "at most 12 observations" are enforced in our own code after
the call, because strict schemas support only basic JSON-schema keywords.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Confidence = Literal["low", "medium", "high"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Observation(_Strict):
    """A FACT directly visible in the cited log lines. No interpretation."""

    statement: str
    line_ids: list[str]


class Hypothesis(_Strict):
    """A POSSIBLE explanation, with how confident the evidence makes us."""

    statement: str
    confidence: Confidence
    supporting_line_ids: list[str]


class SuspiciousLine(_Strict):
    """A log line that tries to instruct the AI (possible prompt injection)."""

    line_id: str
    reason: str


class LogAnalysis(_Strict):
    summary: str
    observations: list[Observation]
    hypotheses: list[Hypothesis]
    missing_information: list[str]
    suspicious_lines: list[SuspiciousLine]
    evidence_sufficient: bool
