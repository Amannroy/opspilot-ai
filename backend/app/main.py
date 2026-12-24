"""FastAPI application entry point.

Run locally (from the backend/ folder):
    uv run uvicorn app.main:app --reload
"""

from fastapi import FastAPI

from app.api.routes import health
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.app_version)
    app.include_router(health.router)
    return app


app = create_app()
