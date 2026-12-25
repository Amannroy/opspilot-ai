"""The rule-based supervisor: decides which agent runs next. No LLM, fully deterministic.

Fixed order: log_analysis -> knowledge -> diagnostic -> resolution, each AT MOST ONCE
(there are no agent loops). Before each agent the supervisor checks its inputs and budget:

- log_analysis  skipped when no logs were supplied
- knowledge     always runs (the description is enough to search the runbooks)
- diagnostic    skipped unless the investigation is an authorised demo scenario: the tools
                only hold fictional ShopKart data, which must never become evidence for a
                real user incident
- any LLM agent skipped when the time limit is nearly reached or the remaining tokens are
                needed for the final report
- resolution    always runs last; it falls back to a deterministic report when no LLM call
                is possible
"""

from dataclasses import dataclass

from app.agents.diagnostic_agent import SKIP_REAL_INCIDENT
from app.services.input_preparation import PreparedInput

AGENT_ORDER = ("log_analysis", "knowledge", "diagnostic", "resolution")
FINISH = "finish"

RESOLUTION_RESERVE_TOKENS = 6000  # always keep enough budget for the final report call (measured: ~5.2K)
MIN_TOKENS = {"log_analysis": 2500, "knowledge": 2000, "diagnostic": 4000}  # typical cost, measured in Phases 4-6
MIN_SECONDS_FOR_AGENT = 20.0


@dataclass(frozen=True)
class Decision:
    next: str  # an agent name or FINISH
    skipped: tuple[tuple[str, str], ...] = ()  # (agent, reason) decided on the way
    reason: str = ""  # why `next` was chosen (kept in the audit trail)


def skip_reason(agent: str, prepared: PreparedInput, remaining_tokens: int, remaining_seconds: float) -> str | None:
    if agent == "log_analysis" and not prepared.log_lines:
        return "No logs were supplied."
    if agent == "diagnostic" and (prepared.data_source != "simulated" or not prepared.scenario_id):
        return SKIP_REAL_INCIDENT
    if remaining_seconds < MIN_SECONDS_FOR_AGENT:
        return "Skipped: the investigation's time limit was nearly reached."
    if remaining_tokens < RESOLUTION_RESERVE_TOKENS + MIN_TOKENS[agent]:
        return "Skipped: the remaining token budget is reserved for the final report."
    return None


def decide_next(visited: list[str], prepared: PreparedInput, remaining_tokens: int, remaining_seconds: float) -> Decision:
    skipped: list[tuple[str, str]] = []
    for agent in AGENT_ORDER:
        if agent in visited:
            continue
        if agent == "resolution":
            return Decision(next=agent, skipped=tuple(skipped), reason="All evidence-gathering agents are done.")
        reason = skip_reason(agent, prepared, remaining_tokens, remaining_seconds)
        if reason:
            skipped.append((agent, reason))
            continue
        return Decision(next=agent, skipped=tuple(skipped), reason="Inputs available and within budget.")
    return Decision(next=FINISH, skipped=tuple(skipped), reason="Report ready.")
