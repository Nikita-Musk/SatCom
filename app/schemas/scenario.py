from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.budget import BudgetRequest


class ScenarioIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field("", max_length=2000)
    request: BudgetRequest


class ScenarioSummary(BaseModel):
    id: int
    name: str
    description: str
    updated_at: datetime


class ScenarioOut(ScenarioSummary):
    created_at: datetime
    request: BudgetRequest | None = Field(
        None, description="null for a scenario saved in the old (single-station) format: it cannot be opened"
    )
    legacy: bool = False
