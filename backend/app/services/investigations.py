"""Creating and running investigations: quotas, concurrency, background execution, stale cleanup.

Life cycle of one investigation:
    POST /investigations
      1. concurrency slot   (max_concurrent_investigations; 512 MB host) ... else 503
      2. LLM cooldown       (provider said "rate limited" recently) .......... else 503
      3. quotas             guest 5 per session, user N per 24 h, global N per 24 h ... else 429/503
      4. row created with status RUNNING (redacted description only), 202 returned
      5. background task:   LangGraph workflow -> validated report
      6. conditional save:  UPDATE ... WHERE status = 'running' (never overwrites a swept row)
      7. slot released in `finally`, whatever happened

A RUNNING row can never stay RUNNING forever: if the process dies mid-investigation, the
stale sweep (on startup and on every read) marks rows older than the deadline + grace FAILED.
"""

import logging
import math
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import Principal
from app.core.config import get_settings
from app.core.memory import release_free_memory
from app.core.logs import log_crash
from app.db.models import Investigation, InvestigationStatus
from app.llm.base import LLMClient
from app.llm.budget import BudgetedLLM, quota_guard
from app.llm.ledger import has_room_for_an_investigation, usage_recorder
from app.mcp_client import MCPDiagnosticsClient
from app.rag.store import KnowledgeBase
from app.services.access import GUEST_INVESTIGATION_LIMIT
from app.services.input_preparation import PreparedInput
from app.workflow.graph import WorkflowDeps, investigation_failed, run_investigation

logger = logging.getLogger("opspilot.investigations")

# An agent call can overrun the deadline (one LLM call: 30 s timeout x 3 attempts + rate-limit
# waits), so a row is only declared stale well after the deadline.
STALE_GRACE_SECONDS = 360
STALE_MESSAGE = "The investigation did not finish (time limit exceeded or the server restarted). Please run it again."
INTERNAL_FAILURE = "The investigation failed because of an internal error. Please try again."


# ---------- Concurrency ----------


class InvestigationSlots:
    """At most N investigations run at once. Acquired in the request, released by the background task."""

    def __init__(self, size: int) -> None:
        self._semaphore = threading.BoundedSemaphore(size)

    def try_acquire(self) -> bool:
        return self._semaphore.acquire(blocking=False)

    def release(self) -> None:
        self._semaphore.release()


_slots: InvestigationSlots | None = None
_slots_lock = threading.Lock()


def get_slots() -> InvestigationSlots:
    global _slots
    with _slots_lock:
        if _slots is None:
            _slots = InvestigationSlots(get_settings().max_concurrent_investigations)
        return _slots


# ---------- Quotas (protect the shared free LLM quota) ----------


def _count(db: Session, *conditions) -> int:  # noqa: ANN002
    return db.scalar(select(func.count()).select_from(Investigation).where(*conditions)) or 0


def check_quotas(db: Session, principal: Principal) -> None:
    settings = get_settings()
    since = datetime.now(UTC) - timedelta(hours=24)
    cooldown = quota_guard.cooldown_remaining()
    if cooldown > 0:
        wait = "in a minute" if cooldown <= 90 else f"in about {math.ceil(cooldown / 60)} minutes"
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            f"The free AI quota is temporarily used up. Please try again {wait}.",
            headers={"Retry-After": str(int(cooldown) + 1)},
        )
    if principal.is_guest:
        if _count(db, Investigation.guest_session_id == principal.guest_session_id) >= GUEST_INVESTIGATION_LIMIT:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"Demo sessions can run {GUEST_INVESTIGATION_LIMIT} investigations. Register for more.",
            )
    else:
        assert principal.user is not None
        if _count(db, Investigation.user_id == principal.user.id, Investigation.created_at >= since) >= settings.user_daily_investigation_limit:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"You can run {settings.user_daily_investigation_limit} investigations per 24 hours on this free demo.",
            )
    if _count(db, Investigation.created_at >= since) >= settings.global_daily_investigation_limit:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Today's free demo capacity is used up. Please try again tomorrow.",
            headers={"Retry-After": "3600"},
        )
    # The daily LLM ledger: start only if this investigation's worst case (every call retried,
    # full token budget) still fits under the free provider's daily request and token limits.
    if not has_room_for_an_investigation(db):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Today's free AI quota is nearly used up. Please try again later.",
            headers={"Retry-After": "3600"},
        )


# ---------- Stale RUNNING rows ----------


def fail_stale_investigations(db: Session) -> int:
    """Mark RUNNING rows older than the deadline + grace as FAILED. Returns how many."""
    cutoff = datetime.now(UTC) - timedelta(seconds=get_settings().investigation_timeout_seconds + STALE_GRACE_SECONDS)
    result = db.execute(
        update(Investigation)
        .where(Investigation.status == InvestigationStatus.RUNNING, Investigation.created_at < cutoff)
        .values(status=InvestigationStatus.FAILED, error_message=STALE_MESSAGE)
    )
    db.commit()
    return result.rowcount or 0


# ---------- Creating and running ----------


@dataclass
class RunnerDeps:
    """Everything an investigation needs; tests replace each part."""

    llm_factory: Callable[[], LLMClient]  # called in the request, so a missing key fails before any row exists
    session_factory: sessionmaker[Session]
    knowledge_base: Callable[[], KnowledgeBase]
    mcp_factory: Callable[[], MCPDiagnosticsClient] = MCPDiagnosticsClient


def create_investigation(db: Session, principal: Principal, prepared: PreparedInput) -> Investigation:
    investigation = Investigation(
        user_id=None if principal.is_guest else principal.user.id,  # type: ignore[union-attr]
        guest_session_id=principal.guest_session_id if principal.is_guest else None,
        description=prepared.description,  # the redacted version only; logs are never stored
        scenario_id=prepared.scenario_id,
        status=InvestigationStatus.RUNNING,
    )
    db.add(investigation)
    db.commit()
    db.refresh(investigation)
    return investigation


# Investigations this process is running right now. On a graceful shutdown (deploy, restart)
# they cannot finish, so they are marked FAILED at once instead of looking "running" until the
# stale sweep. Only this process's own rows: during a zero-downtime deploy the other instance's
# investigations are left alone.
_in_progress: set[uuid.UUID] = set()
_in_progress_lock = threading.Lock()


def fail_in_progress_on_shutdown(session_factory: Callable[[], Session]) -> int:
    with _in_progress_lock:
        ids = list(_in_progress)
    if not ids:
        return 0
    with session_factory() as db:
        result = db.execute(
            update(Investigation)
            .where(Investigation.id.in_(ids), Investigation.status == InvestigationStatus.RUNNING)
            .values(status=InvestigationStatus.FAILED, error_message=STALE_MESSAGE)
        )
        db.commit()
    return result.rowcount or 0


def execute_investigation(
    investigation_id: uuid.UUID, prepared: PreparedInput, llm_client: LLMClient, deps: RunnerDeps, slots: InvestigationSlots
) -> None:
    """Background task. Never raises; always leaves the row COMPLETED or FAILED and frees the slot."""
    with _in_progress_lock:
        _in_progress.add(investigation_id)
    settings = get_settings()
    report_json: dict | None = None
    error: str | None = INTERNAL_FAILURE
    final_status = InvestigationStatus.FAILED
    try:
        llm = BudgetedLLM(
            llm_client,
            settings.investigation_token_budget,
            time.monotonic() + settings.investigation_timeout_seconds,
            max_calls=settings.investigation_max_llm_calls,
            on_usage=usage_recorder(deps.session_factory, investigation_id),
        )
        report = run_investigation(prepared, WorkflowDeps(llm=llm, knowledge_base=deps.knowledge_base, mcp_factory=deps.mcp_factory))
        report_json = report.model_dump(mode="json")
        error = investigation_failed(report)
        final_status = InvestigationStatus.FAILED if error else InvestigationStatus.COMPLETED
    except Exception as crash:
        log_crash(logger, "investigation crashed", crash, investigation_id=str(investigation_id))  # no user content
    finally:
        try:
            with deps.session_factory() as db:
                saved = db.execute(
                    update(Investigation)
                    .where(Investigation.id == investigation_id, Investigation.status == InvestigationStatus.RUNNING)
                    .values(status=final_status, report=report_json, error_message=error)
                ).rowcount
                db.commit()
            if not saved:
                logger.warning("investigation result not saved: no longer running", extra={"investigation_id": str(investigation_id)})
        except Exception as save_error:
            log_crash(logger, "could not save investigation result", save_error, investigation_id=str(investigation_id))
        finally:
            with _in_progress_lock:
                _in_progress.discard(investigation_id)
            release_free_memory()  # hand the run's freed memory back before the next one (512 MB host)
            slots.release()
