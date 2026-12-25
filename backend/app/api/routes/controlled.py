"""Controlled test service: a tiny demo API inside OpsPilot that fails ON PURPOSE.

It gives the diagnostics MCP server something REAL to health-check (labelled "live"),
so the app can show the difference between live checks and simulated ShopKart metrics.
It touches no data and has no side effects.
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/controlled-service", tags=["controlled test service"])


@router.get("/health")
def controlled_health() -> dict:
    return {"service": "controlled-test-api", "status": "up"}


@router.get("/orders")
def controlled_orders() -> JSONResponse:
    # Intentional failure for the demo: the process is up, but this endpoint always errors.
    return JSONResponse(status_code=500, content={"error": "intentional demo failure: order lookup unavailable"})
