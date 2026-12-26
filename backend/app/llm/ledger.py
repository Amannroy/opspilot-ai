"""Daily LLM ledger: keeps the whole deployment under the provider's free DAILY limits.

Per investigation, `BudgetedLLM` already bounds what one run can use:
- at most `investigation_max_llm_calls` calls, each at most MAX_ATTEMPTS provider requests;
- at most `investigation_token_budget` tokens, counting failed attempts too, plus at most one
  call's overshoot (the budget is checked before a call, so the last call can exceed it).

Only one investigation runs at a time. So if a new run starts only when
`used_today + its worst case <= daily limit`, the daily limit cannot be exceeded. Usage is
recorded per call in the `llm_usage` table, so the count survives restarts and free-tier sleep.

Limitation: the ledger sees only this deployment. Groq's limits apply to the whole Groq
organization, so other use of the same account (e.g. local evaluation runs) shares the quota.
"""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import LLMUsage
from app.llm.groq_client import MAX_ATTEMPTS

logger = logging.getLogger(__name__)

# One call can overshoot the token budget: prompt (log lines + context, a few thousand tokens)
# plus up to llm_max_output_tokens of output.
SINGLE_CALL_OVERSHOOT_TOKENS = 8_000


def worst_case_requests() -> int:
    return get_settings().investigation_max_llm_calls * MAX_ATTEMPTS


def worst_case_tokens() -> int:
    return get_settings().investigation_token_budget + SINGLE_CALL_OVERSHOOT_TOKENS


def usage_last_24h(db: Session) -> tuple[int, int]:
    since = datetime.now(UTC) - timedelta(hours=24)
    requests, tokens = db.execute(
        select(func.coalesce(func.sum(LLMUsage.requests), 0), func.coalesce(func.sum(LLMUsage.tokens), 0)).where(
            LLMUsage.created_at >= since
        )
    ).one()
    return int(requests), int(tokens)


def has_room_for_an_investigation(db: Session) -> bool:
    settings = get_settings()
    requests, tokens = usage_last_24h(db)
    return (
        requests + worst_case_requests() <= settings.llm_daily_request_limit
        and tokens + worst_case_tokens() <= settings.llm_daily_token_limit
    )


def usage_recorder(session_factory: Callable[[], Session], investigation_id: uuid.UUID | None) -> Callable[[int, int], None]:
    """A callback for BudgetedLLM: writes one ledger row per LLM call. Never raises."""

    def record(requests: int, tokens: int) -> None:
        try:
            with session_factory() as db:
                db.add(LLMUsage(investigation_id=investigation_id, requests=requests, tokens=tokens))
                # Keep the table small: rows older than two days are no longer needed.
                db.execute(delete(LLMUsage).where(LLMUsage.created_at < datetime.now(UTC) - timedelta(days=2)))
                db.commit()
        except Exception:  # accounting must never break an investigation
            logger.exception("could not record LLM usage")

    return record
