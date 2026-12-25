from fastapi import APIRouter

from app.fixtures import list_scenarios
from app.schemas.demo import ScenarioSummary

router = APIRouter(prefix="/demo", tags=["demo"])


@router.get("/scenarios", response_model=list[ScenarioSummary])
def demo_scenarios() -> list[ScenarioSummary]:
    """Public list of the predefined ShopKart demo scenarios (the only ones guests may run)."""
    return [ScenarioSummary.model_validate(s.model_dump()) for s in list_scenarios()]
