from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Typed shape of GET /health. FastAPI validates and documents it automatically."""

    status: Literal["ok"]
    service: str
    version: str
    environment: str
