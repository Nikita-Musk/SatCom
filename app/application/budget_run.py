from dataclasses import dataclass
from typing import Literal

from app.application.auto_inputs import Assumption
from app.domain.adjacent_satellite import AdjacentSatelliteAssessment
from app.domain.carrier_budget import BudgetResult, CarrierBudget

Mode = Literal["sized", "eirp", "hpa_power"]


@dataclass(frozen=True)
class BudgetRun:
    """One calculation of the carrier budget with the objects needed to describe it."""

    mode: Mode
    budget: CarrierBudget
    result: BudgetResult
    assumptions: tuple[Assumption, ...] = ()
    adjacent: tuple[AdjacentSatelliteAssessment, ...] = ()
    band: str | None = None  # диапазон, по которому подставлены типовые значения (выбранный или по частоте)
