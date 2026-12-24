"""Create database tables from the models.

Run from the backend/ folder:
    uv run python -m app.db.init_db

MVP choice: `create_all` creates missing tables and never alters or drops existing ones.
Schema migrations (Alembic) are deferred future work, as agreed in PRD section 13.
"""

from sqlalchemy import Engine, inspect

from app.db import models  # noqa: F401  (importing registers the models on Base.metadata)
from app.db.base import Base
from app.db.session import get_engine


def create_tables(engine: Engine | None = None) -> list[str]:
    engine = engine or get_engine()
    Base.metadata.create_all(engine)
    return sorted(inspect(engine).get_table_names())


if __name__ == "__main__":
    print("Tables:", ", ".join(create_tables()))
