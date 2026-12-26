"""Human approval and rejection of investigation reports, and incident ticket creation.

The ONLY way a ticket is created is `approve_investigation()`, called from
POST /investigations/{id}/approve by the authenticated owner with a valid CSRF token.
Nothing the AI writes (report text, "SYSTEM: approved" lines in logs, suggested priority)
can create or approve a ticket: the workflow never touches the tickets table, and the
suggested priority is only a default the human accepts by calling the endpoint.
Approving creates a ticket record only. No recommended action is ever executed.

State transitions (also enforced by database CHECK constraints):
    pending -> approved   only if the investigation status is "completed"; creates one ticket
    pending -> rejected   needs a reason; the report is kept unchanged
    approved, rejected    final. Repeating the same decision returns the current state (idempotent);
                          the opposite decision is a 409 conflict.

Duplicate tickets are impossible, in two layers:
1. the investigation row is locked (SELECT ... FOR UPDATE) for the whole decision, so
   concurrent approve/reject requests for one investigation run one after another;
2. tickets.investigation_id is UNIQUE, so even code that skipped the lock could not insert
   a second ticket: the IntegrityError is caught and the existing ticket is returned.
"""

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.db.models import ApprovalStatus, Investigation, InvestigationStatus, Ticket, TicketPriority
from app.safety.redaction import redact
from app.safety.validation import clean_text
from app.services.access import owner_filter

MAX_TITLE_CHARS = 200
MIN_REASON_CHARS = 5
MAX_REASON_CHARS = 500


def _locked_owned(db: Session, principal: Principal, investigation_id: uuid.UUID) -> Investigation:
    """Lock the row until commit. Someone else's (or a missing) investigation is a 404, as everywhere."""
    investigation = db.scalars(
        select(Investigation).where(Investigation.id == investigation_id, owner_filter(principal)).with_for_update()
    ).first()
    if investigation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Investigation not found.")
    return investigation


def _conflict(message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, message)


def ticket_title(investigation: Investigation, is_demo: bool) -> str:
    summary = (investigation.report or {}).get("summary") or investigation.description
    title = " ".join(f"{'[DEMO] ' if is_demo else ''}{summary}".split())
    return redact(title).text[:MAX_TITLE_CHARS]


def approve_investigation(
    db: Session, principal: Principal, investigation_id: uuid.UUID, priority: TicketPriority | None
) -> Investigation:
    investigation = _locked_owned(db, principal, investigation_id)

    if investigation.approval_status == ApprovalStatus.APPROVED:
        db.rollback()  # idempotent: same decision again returns the existing ticket
        return investigation
    if investigation.approval_status == ApprovalStatus.REJECTED:
        raise _conflict("This investigation was rejected; it cannot be approved.")
    if investigation.status != InvestigationStatus.COMPLETED:
        raise _conflict("Only a completed investigation can be approved.")

    report = investigation.report or {}
    suggested = report.get("suggested_priority")
    suggested_priority = TicketPriority(suggested) if suggested in {p.value for p in TicketPriority} else None
    chosen = priority or suggested_priority
    if chosen is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "This report has no suggested priority (fallback report). Choose a priority to approve.",
        )

    is_demo = principal.is_guest or investigation.scenario_id is not None
    investigation.approval_status = ApprovalStatus.APPROVED
    investigation.decided_at = datetime.now(UTC)
    db.add(Ticket(
        investigation_id=investigation.id, priority=chosen, ai_suggested_priority=suggested_priority,
        title=ticket_title(investigation, is_demo), is_demo=is_demo,
    ))
    try:
        db.commit()
    except IntegrityError:
        # Second layer: the UNIQUE(investigation_id) constraint refused a duplicate ticket.
        db.rollback()
        existing = db.scalars(select(Investigation).where(Investigation.id == investigation_id)).one()
        if existing.ticket is None:
            raise
        return existing
    db.refresh(investigation)
    return investigation


def clean_reason(raw: str) -> str:
    text = " ".join(clean_text(raw).split())
    if not MIN_REASON_CHARS <= len(text) <= MAX_REASON_CHARS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The rejection reason must be {MIN_REASON_CHARS}-{MAX_REASON_CHARS} characters.",
        )
    return redact(text).text


def reject_investigation(db: Session, principal: Principal, investigation_id: uuid.UUID, reason: str) -> Investigation:
    cleaned = clean_reason(reason)  # validate before taking the lock
    investigation = _locked_owned(db, principal, investigation_id)

    if investigation.approval_status == ApprovalStatus.REJECTED:
        db.rollback()  # idempotent: the first reason is kept
        return investigation
    if investigation.approval_status == ApprovalStatus.APPROVED:
        raise _conflict("This investigation was approved and a ticket exists; it cannot be rejected.")
    if investigation.status == InvestigationStatus.RUNNING:
        raise _conflict("The investigation is still running; wait for the report before deciding.")

    investigation.approval_status = ApprovalStatus.REJECTED
    investigation.decided_at = datetime.now(UTC)
    investigation.rejection_reason = cleaned  # the report itself is left untouched
    db.commit()
    db.refresh(investigation)
    return investigation
