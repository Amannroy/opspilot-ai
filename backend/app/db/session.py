"""Database connection: one shared engine, short-lived sessions.

- Engine  = the connection pool to PostgreSQL (created once per process).
- Session = a unit of work for one request: queries + changes, then commit/rollback.

We use SQLAlchemy's synchronous API. FastAPI runs normal `def` endpoints in a
thread pool, so sync database calls do not block the server, and sync code is
simpler to read, test and debug for this MVP.
"""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    database_url = get_settings().database_url
    if not database_url:
        raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    # pool_pre_ping checks a pooled connection is still alive before using it.
    # Important for Neon, whose compute scales to zero and drops idle connections.
    return create_engine(database_url, pool_pre_ping=True)


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: gives each request its own session and always closes it."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
