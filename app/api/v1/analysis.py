from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_analysis, get_sensitivity
from app.application.budget_analysis import BudgetAnalysis
from app.application.budget_sensitivity import BudgetSensitivity
from app.schemas.budget import BudgetRequest
from app.schemas.sensitivity import SensitivityResponse
from app.schemas.analysis import (
    ModCodTable,
    ModCodTableRequest,
    SweepParameterInfo,
    SweepRequest,
    SweepResult,
)

router = APIRouter(prefix="/analysis", tags=["analysis"])


@router.get("/parameters", response_model=list[SweepParameterInfo])
def list_parameters(analysis: BudgetAnalysis = Depends(get_analysis)) -> list[SweepParameterInfo]:
    """Parameters that can be swept or solved for."""
    return analysis.parameters()


@router.post("/parameters", response_model=list[SweepParameterInfo])
def parameters_for_scenario(
    request: BudgetRequest, analysis: BudgetAnalysis = Depends(get_analysis)
) -> list[SweepParameterInfo]:
    """The same parameters with their current values in the given scenario (to suggest ranges)."""
    return analysis.parameters(request)


@router.post("/sweep", response_model=SweepResult)
def sweep(body: SweepRequest, analysis: BudgetAnalysis = Depends(get_analysis)) -> SweepResult:
    """Link margin and C/N while one parameter runs through a range. Points that cannot be calculated carry an error."""
    try:
        return analysis.sweep(body.request, body.parameter, body.start, body.stop, body.steps)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/modcods", response_model=ModCodTable)
def modcod_table(body: ModCodTableRequest, analysis: BudgetAnalysis = Depends(get_analysis)) -> ModCodTable:
    """Margin and bit rate of every ModCod of the selected catalog; the fastest working one is marked."""
    try:
        return analysis.modcod_table(body.request, body.target_margin_db)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/sensitivity", response_model=SensitivityResponse)
def sensitivity(request: BudgetRequest, analysis: BudgetSensitivity = Depends(get_sensitivity)) -> SensitivityResponse:
    """
    How far the HPA power can move because of the values the program chose itself: each automatic value is varied by a plausible
    deviation at the power of the base calculation and the change of the margin is expressed as an equivalent HPA power.
    """
    try:
        return analysis.analyse(request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
