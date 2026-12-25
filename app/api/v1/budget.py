from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_carrier_budget_use_case
from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.schemas.budget import BudgetRequest, BudgetResponse

router = APIRouter(tags=["budget"])


@router.post("/budget", response_model=BudgetResponse)
def post_budget(
    request: BudgetRequest, use_case: CalculateCarrierBudget = Depends(get_carrier_budget_use_case)
) -> BudgetResponse:
    """
    End-to-end budget of one carrier through a transponder, for clear sky, rain on the uplink and
    rain on the downlink. Without `uplink.eirp_dbw` / `uplink.hpa_power_w` the minimal uplink power
    and the split of the availability between the legs are found.
    """
    try:
        return use_case.execute(request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
