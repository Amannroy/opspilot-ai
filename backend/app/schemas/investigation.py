import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.db.models import ApprovalStatus, InvestigationStatus


class InvestigationPublic(BaseModel):
    """What an owner may see about their own investigation (owner ids are not exposed)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    description: str
    scenario_id: str | None
    status: InvestigationStatus
    approval_status: ApprovalStatus
    report: dict[str, Any] | None
    error_message: str | None
    created_at: datetime
