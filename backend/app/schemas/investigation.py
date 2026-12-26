import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.db.models import ApprovalStatus, InvestigationStatus, TicketPriority, TicketStatus
from app.schemas.report import InvestigationReport


class TicketPublic(BaseModel):
    """The incident ticket created when the owner approved the report (a database record only)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    priority: TicketPriority  # chosen by the human
    ai_suggested_priority: TicketPriority | None  # what the AI suggested (None for fallback reports)
    status: TicketStatus
    is_demo: bool  # guest session or fictional ShopKart scenario: never a real incident
    created_at: datetime


class ApproveRequest(BaseModel):
    """Omit `priority` to accept the AI's suggestion; send one to override it."""

    model_config = ConfigDict(extra="forbid")

    priority: TicketPriority | None = None


class RejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(max_length=2000)  # cleaned and checked (5-500 chars) by the service


class InvestigationPublic(BaseModel):
    """What an owner may see about their own investigation (owner ids are not exposed).

    `status` is truthful: running -> completed | failed. While it is running, poll
    GET /investigations/{id} every few seconds. `approval_status`: pending -> approved | rejected.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    description: str  # the redacted version
    scenario_id: str | None
    status: InvestigationStatus
    approval_status: ApprovalStatus
    report: InvestigationReport | None
    error_message: str | None
    created_at: datetime
    decided_at: datetime | None  # when it was approved or rejected
    rejection_reason: str | None
    ticket: TicketPublic | None
