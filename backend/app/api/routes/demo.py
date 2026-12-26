from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import Principal, require_principal
from app.core.rate_limit import rate_limit
from app.fixtures import list_scenarios
from app.mcp_client import MCPDiagnosticsClient, MCPUnavailableError
from app.schemas.demo import ScenarioSummary
from app.services.investigations import get_slots

router = APIRouter(prefix="/demo", tags=["demo"])

LIVE_CHECK_TIMEOUT_SECONDS = 10.0


@router.get("/scenarios", response_model=list[ScenarioSummary])
def demo_scenarios() -> list[ScenarioSummary]:
    """Public list of the predefined ShopKart demo scenarios (the only ones guests may run)."""
    return [ScenarioSummary.model_validate(s.model_dump()) for s in list_scenarios()]


@router.get("/live-check", dependencies=[Depends(rate_limit("live_check", limit=6, window_seconds=60))])
def live_check(_principal: Principal = Depends(require_principal)) -> dict:
    """Run the ONE live diagnostic (OpsPilot's own controlled test API, fixed URL) through the real
    MCP server, outside any investigation. Read-only, no LLM involved. It shares the single
    heavy-work slot with investigations, because each MCP subprocess costs ~80 MB on a 512 MB host."""
    slots = get_slots()
    if not slots.try_acquire():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "An investigation is running right now; try the live check again shortly.",
            headers={"Retry-After": "30"},
        )
    try:
        with MCPDiagnosticsClient() as mcp:
            outcome = mcp.call("check_controlled_service", {}, timeout=LIVE_CHECK_TIMEOUT_SECONDS)
    except MCPUnavailableError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "The diagnostics server is unavailable.") from None
    finally:
        slots.release()
    if not outcome.ok or outcome.data is None:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Live check failed: {outcome.error}")
    return {**outcome.data, "elapsed_ms": round(outcome.elapsed_ms)}
