"""Create database tables from the models, and apply small ADDITIVE upgrades to older databases.

Run from the backend/ folder:
    uv run python -m app.db.init_db

MVP choice: `create_all` creates missing tables and never alters or drops existing ones.
A new database (tests, a fresh deployment) gets everything from the models directly.
An existing local database from an earlier phase gets the few columns/constraints added
since then through the idempotent statements below: they only ADD (never drop or rewrite),
and running them twice changes nothing. Full schema migrations (Alembic) remain deferred
future work, as agreed in PRD section 13.
"""

from sqlalchemy import Engine, inspect, text

from app.db import models  # noqa: F401  (importing registers the models on Base.metadata)
from app.db.base import Base
from app.db.session import get_engine


def _add_check(table: str, name: str, condition: str) -> str:
    # PostgreSQL has no "ADD CONSTRAINT IF NOT EXISTS", so check the catalog first.
    return (
        f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{name}') THEN "
        f"ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({condition}); END IF; END $$;"
    )


# Phase 8: approval decisions and demo tickets. Existing rows are all 'pending' with no
# decision fields, so every constraint holds for them.
# Phase 10: the new llm_usage table is created by create_all (new tables need no upgrade step).
ADDITIVE_UPGRADES = [
    "ALTER TABLE investigations ADD COLUMN IF NOT EXISTS decided_at TIMESTAMP WITH TIME ZONE",
    "ALTER TABLE investigations ADD COLUMN IF NOT EXISTS rejection_reason TEXT",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS ai_suggested_priority VARCHAR(20)",
    "ALTER TABLE tickets ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT false",
    _add_check("investigations", "ck_investigations_approval_requires_completed", "approval_status <> 'approved' OR status = 'completed'"),
    _add_check("investigations", "ck_investigations_decided_at_matches_decision", "(approval_status = 'pending') = (decided_at IS NULL)"),
    _add_check("investigations", "ck_investigations_reason_only_when_rejected", "(approval_status = 'rejected') = (rejection_reason IS NOT NULL)"),
    _add_check("tickets", "ck_tickets_ai_suggested_priority", "ai_suggested_priority IN ('low', 'medium', 'high', 'critical')"),
]


def create_tables(engine: Engine | None = None) -> list[str]:
    engine = engine or get_engine()
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        for statement in ADDITIVE_UPGRADES:
            conn.execute(text(statement))
    return sorted(inspect(engine).get_table_names())


if __name__ == "__main__":
    print("Tables:", ", ".join(create_tables()))
