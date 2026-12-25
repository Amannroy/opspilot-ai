"""FastAPI application entry point.

Run locally (from the backend/ folder):
    uv run uvicorn app.main:app --reload
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import auth, controlled, demo, health, investigations
from app.core.body_limit import BodySizeLimitMiddleware
from app.core.config import get_settings
from app.core.csrf import CSRFMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Production: load the embedding model and build the runbook index BEFORE serving, so the
    # first investigation is not slow. Off by default so tests and local runs start instantly.
    if get_settings().rag_warmup_on_startup:
        from app.rag.store import get_knowledge_base

        get_knowledge_base()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(BodySizeLimitMiddleware)  # added last = runs first: rejects huge bodies before anything else
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(demo.router)
    app.include_router(investigations.router)
    app.include_router(controlled.router)
    return app


app = create_app()
