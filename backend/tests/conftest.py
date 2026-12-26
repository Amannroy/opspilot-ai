"""Shared pytest fixtures.

Database tests run against a SEPARATE database named "<your db>_test" on the same local
Postgres server, so running tests never touches development data. It is created
automatically if missing, and all tables are rebuilt at the start of each test run.
"""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.db.base import Base
from app.db.init_db import create_tables
from app.db.session import get_db
from app.main import app


@pytest.fixture(scope="session")
def test_db_url() -> str:
    database_url = get_settings().database_url
    if not database_url:
        pytest.fail("DATABASE_URL is not set: copy .env.example to .env and start `docker compose up -d`.")
    url = make_url(database_url)
    test_url = url.set(database=f"{url.database}_test")

    # Connect to the default "postgres" maintenance database to create the test database.
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": test_url.database}
        ).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{test_url.database}"'))
    admin.dispose()
    return test_url.render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def engine(test_db_url: str) -> Iterator[Engine]:
    engine = create_engine(test_db_url, pool_pre_ping=True)
    Base.metadata.drop_all(engine)  # start every test run from a clean schema
    create_tables(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """A fresh session per test; all rows are wiped afterwards so tests stay independent."""
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.rollback()
    session.close()
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE tickets, investigations, users, llm_usage CASCADE"))


@pytest.fixture
def client(engine: Engine, db: Session) -> Iterator[TestClient]:
    """An HTTP test client whose requests use the test database. Each test gets fresh cookies."""
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db() -> Iterator[Session]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    limiter.reset()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    limiter.reset()



# ---------- RAG (Phase 5): real FastEmbed model, loaded once per test session ----------


@pytest.fixture(scope="session")
def embedder():
    from app.rag.embeddings import FastEmbedEmbedder

    e = FastEmbedEmbedder()
    e.load()
    return e


@pytest.fixture(scope="session")
def kb(embedder):
    """In-memory knowledge base with the five real ShopKart runbooks."""
    from qdrant_client import QdrantClient

    from app.rag.store import KnowledgeBase

    base = KnowledgeBase(QdrantClient(location=":memory:"), embedder)
    base.ingest()
    return base


# ---------- MCP (Phase 6) ----------


@pytest.fixture(scope="session", autouse=True)
def _allow_parallel_mcp_servers_in_tests():
    """Production allows one MCP subprocess at a time (memory). Tests share long-lived ones,
    so they get a bigger pool; the concurrency tests install their own 1-slot semaphore."""
    import threading

    from app import mcp_client

    original = mcp_client._slots
    mcp_client._slots = threading.BoundedSemaphore(16)
    yield
    mcp_client._slots = original
