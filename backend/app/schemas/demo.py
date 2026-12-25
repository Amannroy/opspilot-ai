from typing import Literal

from pydantic import BaseModel, ConfigDict


class ScenarioSummary(BaseModel):
    """Public view of a demo scenario. Logs, metrics and evaluation answers are not included."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    service: str
    description: str
    data_source: Literal["simulated"]
