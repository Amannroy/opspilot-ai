"""Read-only investigation routes with ownership checks.

Creating, approving and rejecting investigations are added in Phases 7–8.
"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_principal
from app.db.models import Investigation
from app.db.session import get_db
from app.schemas.investigation import InvestigationPublic
from app.services.access import get_owned_investigation, list_owned_investigations

router = APIRouter(prefix="/investigations", tags=["investigations"])


@router.get("", response_model=list[InvestigationPublic])
def list_investigations(
    principal: Principal = Depends(require_principal), db: Session = Depends(get_db)
) -> list[Investigation]:
    return list_owned_investigations(db, principal)


@router.get("/{investigation_id}", response_model=InvestigationPublic)
def get_investigation(
    investigation_id: uuid.UUID,
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
) -> Investigation:
    return get_owned_investigation(db, principal, investigation_id)
