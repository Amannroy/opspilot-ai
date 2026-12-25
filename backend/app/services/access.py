"""Access-control rules, kept in one place so every route applies them the same way."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.db.models import Investigation
from app.fixtures import scenario_ids

GUEST_INVESTIGATION_LIMIT = 5  # protects free LLM quota; enforced when investigations are created (Phase 7)


def owner_filter(principal: Principal) -> ColumnElement[bool]:
    """SQL condition meaning 'rows owned by this principal'. Users and guests never overlap."""
    if principal.is_guest:
        return Investigation.guest_session_id == principal.guest_session_id
    assert principal.user is not None
    return Investigation.user_id == principal.user.id


def list_owned_investigations(db: Session, principal: Principal, limit: int = 50) -> list[Investigation]:
    query = (
        select(Investigation)
        .where(owner_filter(principal))
        .order_by(Investigation.created_at.desc())
        .limit(limit)
    )
    return list(db.scalars(query))


def get_owned_investigation(db: Session, principal: Principal, investigation_id: uuid.UUID) -> Investigation:
    """Return the investigation only if this principal owns it.

    The ownership condition is part of the database query itself, and a missing row and
    someone else's row both give 404 — so an attacker cannot even learn that an id exists.
    """
    query = select(Investigation).where(Investigation.id == investigation_id, owner_filter(principal))
    investigation = db.scalars(query).first()
    if investigation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Investigation not found.")
    return investigation


def ensure_scenario_allowed(principal: Principal, scenario_id: str | None, has_custom_logs: bool) -> None:
    """Guests may only run predefined demo scenarios; nobody may use an unknown scenario id."""
    if scenario_id is not None and scenario_id not in scenario_ids():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown demo scenario.")
    if principal.is_guest and (scenario_id is None or has_custom_logs):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Guest demo sessions can only run the predefined demo scenarios. Register to upload your own logs.",
        )
