"""Database tests: connectivity, table creation, relationships and constraints.

Requires local Postgres: `docker compose up -d` from the repository root.
"""

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.db.models import (
    ApprovalStatus,
    Investigation,
    InvestigationStatus,
    Ticket,
    TicketPriority,
    TicketStatus,
    User,
)


def make_user(email: str = "dev@example.com") -> User:
    return User(email=email, password_hash="not-a-real-hash")


def make_investigation(**owner) -> Investigation:
    return Investigation(description="Checkout failing", scenario_id="payment-db-pool-exhaustion", **owner)


# ---------- Connectivity and schema ----------


def test_database_connection_works(db):
    assert db.execute(text("SELECT 1")).scalar() == 1


def test_tables_are_created(engine):
    assert set(inspect(engine).get_table_names()) >= {"users", "investigations", "tickets"}


def test_ticket_investigation_id_has_unique_constraint(engine):
    unique_constraints = inspect(engine).get_unique_constraints("tickets")
    assert any(uc["column_names"] == ["investigation_id"] for uc in unique_constraints)


# ---------- Defaults and relationships ----------


def test_user_owns_investigations_and_defaults_are_set(db):
    user = make_user()
    user.investigations.append(make_investigation())
    db.add(user)
    db.commit()

    saved = db.scalars(select(Investigation)).one()
    assert saved.user_id == user.id
    assert saved.user.email == "dev@example.com"
    assert saved.status == InvestigationStatus.RUNNING
    assert saved.approval_status == ApprovalStatus.PENDING
    assert saved.created_at is not None
    assert saved.report is None


def test_guest_session_can_own_an_investigation(db):
    db.add(make_investigation(guest_session_id="guest-abc123"))
    db.commit()

    saved = db.scalars(select(Investigation)).one()
    assert saved.user_id is None
    assert saved.guest_session_id == "guest-abc123"


def test_report_is_stored_as_json(db):
    inv = make_investigation(guest_session_id="guest-1")
    inv.report = {"summary": "Pool exhausted", "evidence": [{"source_type": "log", "source_id": "L9"}]}
    inv.status = InvestigationStatus.COMPLETED
    db.add(inv)
    db.commit()
    db.expire_all()

    saved = db.scalars(select(Investigation)).one()
    assert saved.report["evidence"][0]["source_id"] == "L9"


def test_ticket_links_to_investigation(db):
    inv = make_investigation(guest_session_id="guest-1")
    inv.ticket = Ticket(priority=TicketPriority.CRITICAL, title="Checkout payments failing")
    db.add(inv)
    db.commit()

    ticket = db.scalars(select(Ticket)).one()
    assert ticket.investigation_id == inv.id
    assert ticket.status == TicketStatus.OPEN
    assert ticket.investigation.ticket is ticket


def test_deleting_user_deletes_their_investigations_and_tickets(db):
    user = make_user()
    inv = make_investigation()
    inv.ticket = Ticket(priority=TicketPriority.HIGH, title="t")
    user.investigations.append(inv)
    db.add(user)
    db.commit()

    db.delete(user)
    db.commit()

    assert db.scalars(select(Investigation)).all() == []
    assert db.scalars(select(Ticket)).all() == []


# ---------- Constraints (the database must reject bad data) ----------


def test_duplicate_ticket_for_same_investigation_is_rejected(db):
    inv = make_investigation(guest_session_id="guest-1")
    db.add(inv)
    db.commit()

    db.add(Ticket(investigation_id=inv.id, priority=TicketPriority.HIGH, title="first"))
    db.commit()

    db.add(Ticket(investigation_id=inv.id, priority=TicketPriority.HIGH, title="duplicate"))
    with pytest.raises(IntegrityError, match="uq_tickets_investigation_id"):
        db.commit()


def test_duplicate_user_email_is_rejected(db):
    db.add(make_user("same@example.com"))
    db.commit()
    db.add(make_user("same@example.com"))
    with pytest.raises(IntegrityError):
        db.commit()


def test_investigation_without_owner_is_rejected(db):
    db.add(make_investigation())
    with pytest.raises(IntegrityError, match="ck_investigations_exactly_one_owner"):
        db.commit()


def test_investigation_with_two_owners_is_rejected(db):
    user = make_user()
    db.add(user)
    db.commit()
    db.add(make_investigation(user_id=user.id, guest_session_id="guest-1"))
    with pytest.raises(IntegrityError, match="ck_investigations_exactly_one_owner"):
        db.commit()


def test_invalid_status_value_is_rejected_by_database(db):
    inv = make_investigation(guest_session_id="guest-1")
    db.add(inv)
    db.commit()
    # Bypass the Python enum to prove the database CHECK constraint itself protects the data.
    with pytest.raises(IntegrityError):
        db.execute(text("UPDATE investigations SET status = 'hacked'"))
        db.commit()


# ---------- Additive upgrade of an older (Phase 7) database ----------


def test_create_tables_upgrades_a_phase7_database_and_is_idempotent(engine):
    """A local database from before Phase 8 lacks the approval columns and rules; create_tables adds
    them without dropping data, and running it again changes nothing."""
    from sqlalchemy import text

    from app.db.init_db import create_tables

    phase8_checks = ["ck_investigations_approval_requires_completed", "ck_investigations_decided_at_matches_decision",
                     "ck_investigations_reason_only_when_rejected", "ck_tickets_ai_suggested_priority"]
    with engine.begin() as conn:  # turn the test schema back into the Phase 7 shape
        for name in phase8_checks:
            table = name.split("_")[1]
            conn.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT {name}"))
        conn.execute(text("ALTER TABLE investigations DROP COLUMN decided_at, DROP COLUMN rejection_reason"))
        conn.execute(text("ALTER TABLE tickets DROP COLUMN ai_suggested_priority, DROP COLUMN is_demo"))
    create_tables(engine)
    create_tables(engine)
    inspector = inspect(engine)
    assert {"decided_at", "rejection_reason"} <= {c["name"] for c in inspector.get_columns("investigations")}
    assert {"ai_suggested_priority", "is_demo"} <= {c["name"] for c in inspector.get_columns("tickets")}
    checks = {c["name"] for t in ("investigations", "tickets") for c in inspector.get_check_constraints(t)}
    assert set(phase8_checks) <= checks
