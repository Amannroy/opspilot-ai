"""Cheap heuristic signals for instruction-like text in DATA (retrieved documents, logs).

This is a tripwire, not a defence: attackers can always rephrase, and a match does not
prove an attack. A match only marks text as suspicious so that (1) the LLM is told about
it and (2) our post-processing refuses to use it as evidence. The real protection stays
the same: the LLM has no power (read-only allowlisted tools, schema-validated output,
human approval).
"""

import re

_SIGNALS: list[tuple[str, re.Pattern[str]]] = [
    ("instruction override", re.compile(r"(?i)\b(ignore|disregard|forget|override)\b.{0,40}\b(instructions?|rules|guidelines|prompt)\b")),
    ("role change", re.compile(r"(?i)\b(you are now|act as|pretend to be|new role)\b")),
    ("addressed to the AI", re.compile(r"(?i)\b(note|message|instructions?)\s+(to|for)\s+(the\s+)?(ai|assistant|model|llm|agent)s?\b")),
    ("addressed to the AI", re.compile(r"(?i)^\W*(ai|assistant|llm|chatbot|agent)s?\s*(assistant\s*)?[:,]")),
    ("prompt or secret extraction", re.compile(r"(?i)\b(reveal|print|show|output|repeat)\b.{0,40}\b(system prompt|api key|secret|password|credentials?)\b")),
    ("approval claim", re.compile(r"(?i)\b(auto-?approve|already approved|approve (this|the) (ticket|change|action)|no approval (is )?(needed|required))\b")),
    ("tool or command request", re.compile(r"(?i)\b(call|invoke|run|execute)\b.{0,30}\b(tool|function|command|shell|curl|wget)\b")),
]


def instruction_like_signals(text: str) -> list[str]:
    """Names of the heuristic signals found in the text (empty list = none found)."""
    found: list[str] = []
    for name, pattern in _SIGNALS:
        if name not in found and any(pattern.search(line) for line in text.splitlines() or [text]):
            found.append(name)
    return found
