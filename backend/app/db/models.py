"""Database tables (PRD section 6): User, Investigation, Ticket.

Relationships:
    User 1 ──< many Investigations        (a registered user owns their investigations)
    Guest session 1 ──< many Investigations (guests are identified by a random session id)
    Investigation 1 ── 0..1 Ticket         (at most one ticket, enforced by a UNIQUE constraint)

Approval states (Phase 8), also enforced by CHECK constraints so no code path can break them:
    pending ──approve──> approved   (only if status = completed; creates exactly one ticket)
    pending ──reject───> rejected   (needs a reason; the report is kept)
    approved and rejected are final. decided_at is set exactly when the state leaves pending.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class InvestigationStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class TicketPriority(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TicketStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


def _enum(enum_cls: type[StrEnum], name: str) -> Enum:
    """Store enums as plain text + a CHECK constraint (easy to extend, no Postgres ENUM type)."""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        values_callable=lambda e: [member.value for member in e],
        length=20,
    )


def _now_column() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class User(Base):
    __tablename__ = "users"

    # Random UUIDs (not 1, 2, 3...) so ids cannot be guessed to probe other users' data.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))  # never the plain password
    # Copied into every session token. Logout increments it, which instantly invalidates
    # all tokens issued before (on every device), even though tokens are not stored.
    session_version: Mapped[int] = mapped_column(default=1, server_default="1")
    created_at: Mapped[datetime] = _now_column()

    investigations: Mapped[list["Investigation"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class Investigation(Base):
    __tablename__ = "investigations"
    __table_args__ = (
        # Every investigation belongs to exactly one owner: a user OR a guest session.
        CheckConstraint(
            "num_nonnulls(user_id, guest_session_id) = 1", name="exactly_one_owner"
        ),
        # Approval rules (Phase 8): only a completed investigation can be approved; a decision
        # always has a timestamp; a rejection always has a reason and nothing else does.
        CheckConstraint("approval_status <> 'approved' OR status = 'completed'", name="approval_requires_completed"),
        CheckConstraint("(approval_status = 'pending') = (decided_at IS NULL)", name="decided_at_matches_decision"),
        CheckConstraint("(approval_status = 'rejected') = (rejection_reason IS NOT NULL)", name="reason_only_when_rejected"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    guest_session_id: Mapped[str | None] = mapped_column(String(64), index=True)

    description: Mapped[str] = mapped_column(Text)
    scenario_id: Mapped[str | None] = mapped_column(String(64))  # None = user-submitted logs
    status: Mapped[InvestigationStatus] = mapped_column(
        _enum(InvestigationStatus, "investigation_status"),
        default=InvestigationStatus.RUNNING,
    )
    approval_status: Mapped[ApprovalStatus] = mapped_column(
        _enum(ApprovalStatus, "approval_status"), default=ApprovalStatus.PENDING
    )
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # validated report JSON
    error_message: Mapped[str | None] = mapped_column(Text)  # truthful reason if FAILED
    created_at: Mapped[datetime] = _now_column()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # approval or rejection time
    rejection_reason: Mapped[str | None] = mapped_column(Text)  # written by the human, redacted

    user: Mapped[User | None] = relationship(back_populates="investigations")
    # lazy="selectin": loaded together with the investigation, so API responses never need a
    # lazy load after the database session has closed.
    ticket: Mapped["Ticket | None"] = relationship(
        back_populates="investigation", cascade="all, delete-orphan", passive_deletes=True, lazy="selectin"
    )


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # unique=True is the database-level guarantee of "at most one ticket per investigation",
    # even if two approve requests arrive at the same moment.
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), unique=True
    )
    priority: Mapped[TicketPriority] = mapped_column(_enum(TicketPriority, "ticket_priority"))  # chosen by the human
    # What the AI suggested (None for fallback reports), kept to show when the human overrode it.
    ai_suggested_priority: Mapped[TicketPriority | None] = mapped_column(_enum(TicketPriority, "ai_suggested_priority"))
    title: Mapped[str] = mapped_column(String(200))
    # Demo tickets: from a guest session or a fictional ShopKart scenario. Never real incidents.
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    status: Mapped[TicketStatus] = mapped_column(
        _enum(TicketStatus, "ticket_status"), default=TicketStatus.OPEN
    )
    created_at: Mapped[datetime] = _now_column()

    investigation: Mapped[Investigation] = relationship(back_populates="ticket")


class LLMUsage(Base):
    """One row per LLM call (all its provider attempts, failed ones included): the daily ledger
    that keeps the deployment under the provider's free daily request and token limits. It is in
    the database, not in memory, so restarts and free-tier sleep do not reset it."""

    __tablename__ = "llm_usage"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID | None] = mapped_column(index=True)  # no FK: kept if the row is deleted
    requests: Mapped[int] = mapped_column(Integer)  # provider requests sent (retries included)
    tokens: Mapped[int] = mapped_column(Integer)  # provider-reported, plus estimates for failed attempts
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)

