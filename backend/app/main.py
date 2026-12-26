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
from app.core.proxy_trust import TrustedProxyMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Bound concurrent sync work (requests + background investigations) to protect memory.
    import anyio.to_thread

    anyio.to_thread.current_default_thread_limiter().total_tokens = get_settings().max_worker_threads
    # Production: load the embedding model and build the runbook index BEFORE serving, so the
    # first investigation is not slow. Off by default so tests and local runs start instantly.
    if get_settings().rag_warmup_on_startup:
        from app.rag.store import get_knowledge_base

        get_knowledge_base()
    yield
    # Graceful shutdown (deploy/restart): investigations still running in THIS process cannot
    # finish, so tell their users now instead of after the stale-sweep deadline.
    if get_settings().database_url:
        try:
            from app.db.session import get_session_factory
            from app.services.investigations import fail_in_progress_on_shutdown

            fail_in_progress_on_shutdown(get_session_factory())
        except Exception:  # never block shutdown
            pass


def create_app() -> FastAPI:
    settings = get_settings()
    # API docs and the OpenAPI schema only outside production. In production every request comes
    # through the Next.js proxy, which adds the trusted secret to ANY /api/* path, so the proxy gate
    # alone does not hide them (found by the production audit: /api/docs was public).
    docs = settings.app_env != "production"
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.add_middleware(CSRFMiddleware)
    app.add_middleware(BodySizeLimitMiddleware)  # rejects huge bodies before anything else
    app.add_middleware(TrustedProxyMiddleware)  # added last = runs first: production refuses non-proxy callers
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(demo.router)
    app.include_router(investigations.router)
    app.include_router(controlled.router)
    return app


app = create_app()
