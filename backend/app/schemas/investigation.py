import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.db.models import ApprovalStatus, InvestigationStatus
from app.schemas.report import InvestigationReport


class InvestigationPublic(BaseModel):
    """What an owner may see about their own investigation (owner ids are not exposed).

    `status` is truthful: running -> completed | failed. While it is running, poll
    GET /investigations/{id} every few seconds.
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
