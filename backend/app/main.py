"""FastAPI application entry point.

Run locally (from the backend/ folder):
    uv run uvicorn app.main:app --reload
"""

from fastapi import FastAPI

from app.api.routes import auth, demo, health, investigations
from app.core.config import get_settings
from app.core.csrf import CSRFMiddleware


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.app_version)
    app.add_middleware(CSRFMiddleware)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(demo.router)
    app.include_router(investigations.router)
    return app


app = create_app()
