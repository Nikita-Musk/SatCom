from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_analysis
from app.application.analysis import LinkAnalysis
from app.schemas.link_budget import LinkBudgetRequest
from app.schemas.analysis import (
    ModCodTable,
    ModCodTableRequest,
    SolveRequest,
    SolveResult,
    SweepParameterInfo,
    SweepRequest,
    SweepResult,
)

router = APIRouter(prefix="/analysis", tags=["analysis"])


@router.get("/parameters", response_model=list[SweepParameterInfo])
def list_parameters(analysis: LinkAnalysis = Depends(get_analysis)) -> list[SweepParameterInfo]:
    """Parameters that can be swept or solved for."""
    return analysis.parameters()


@router.post("/parameters", response_model=list[SweepParameterInfo])
def parameters_for_scenario(
    request: LinkBudgetRequest, analysis: LinkAnalysis = Depends(get_analysis)
) -> list[SweepParameterInfo]:
    """The same parameters with their current values in the given scenario (to suggest ranges)."""
    return analysis.parameters(request)


@router.post("/sweep", response_model=SweepResult)
def sweep(body: SweepRequest, analysis: LinkAnalysis = Depends(get_analysis)) -> SweepResult:
    """Link margin and C/N while one parameter runs through a range. Points that cannot be calculated carry an error."""
    try:
        return analysis.sweep(body.request, body.parameter, body.start, body.stop, body.steps)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/modcods", response_model=ModCodTable)
def modcod_table(body: ModCodTableRequest, analysis: LinkAnalysis = Depends(get_analysis)) -> ModCodTable:
    """Margin and bit rate of every ModCod of the selected catalog; the fastest working one is marked."""
    try:
        return analysis.modcod_table(body.request, body.target_margin_db)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/solve", response_model=SolveResult)
def solve(body: SolveRequest, analysis: LinkAnalysis = Depends(get_analysis)) -> SolveResult:
    """Find the value of one parameter that gives the requested link margin."""
    try:
        return analysis.solve(body.request, body.parameter, body.target_margin_db, body.low, body.high)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
