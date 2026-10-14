from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.budget import BudgetRequest, BudgetResponse


class SatmasterCompareRequest(BaseModel):
    html: str = Field(..., min_length=1, max_length=2_000_000, description="The HTML page of a SatMaster Pro report")
    weather: Literal["printed", "itu", "sized"] = Field(
        "itu",
        description=(
            "printed: the attenuations, XPD, HPA power and availability split printed in the report are fed in, only the "
            "formulas of the budget are compared; itu: our ITU-R weather with the report's availability split (the "
            "difference is the propagation models); sized: as itu, and the availability split is found too"
        ),
    )
    rainfall_map: Literal["ITU-R P.837-7", "ITU-R P.837-6"] = Field("ITU-R P.837-6", description="SatMaster Pro uses P.837-6")


class ComparisonRowDto(BaseModel):
    section: str
    label: str
    column: str = Field(description="Clear / Rain Up / Rain Dn, Up / Down, or empty for a single value")
    reported: float = Field(description="Value printed in the SatMaster report")
    ours: float | None = Field(description="Our value; null when it does not exist (e.g. no rain)")
    difference: float | None
    tolerance: float
    ok: bool
    known: str = Field("", description="Why the difference is known and not reproduced; empty for an ordinary row")


class SatmasterCompareResponse(BaseModel):
    weather: Literal["printed", "itu", "sized"]
    title: dict[str, str] = Field(description="Service, satellite and ModCod lines of the report header")
    rows: list[ComparisonRowDto]
    mismatches: int = Field(description="Rows outside the tolerance without a known reason")
    known_differences: int
    notes: list[str]
    request: BudgetRequest = Field(description="The inputs of the report as our request (open it in the form)")
    budget: BudgetResponse
