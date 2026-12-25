"""Database tables (PRD section 6): User, Investigation, Ticket.

Relationships:
    User 1 ──< many Investigations        (a registered user owns their investigations)
    Guest session 1 ──< many Investigations (guests are identified by a random session id)
    Investigation 1 ── 0..1 Ticket         (at most one ticket, enforced by a UNIQUE constraint)
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, String, Text, func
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

    user: Mapped[User | None] = relationship(back_populates="investigations")
    ticket: Mapped["Ticket | None"] = relationship(
        back_populates="investigation", cascade="all, delete-orphan", passive_deletes=True
    )


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # unique=True is the database-level guarantee of "at most one ticket per investigation",
    # even if two approve requests arrive at the same moment.
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("investigations.id", ondelete="CASCADE"), unique=True
    )
    priority: Mapped[TicketPriority] = mapped_column(_enum(TicketPriority, "ticket_priority"))
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[TicketStatus] = mapped_column(
        _enum(TicketStatus, "ticket_status"), default=TicketStatus.OPEN
    )
    created_at: Mapped[datetime] = _now_column()

    investigation: Mapped[Investigation] = relationship(back_populates="ticket")
