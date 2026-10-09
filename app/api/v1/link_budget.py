from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.calculations.dvbs2 import DVBS2_MODCODS
from app.schemas.link_budget import LinkBudgetRequest, LinkBudgetResponse
from app.services.link_budget_service import calculate_link_budget

router = APIRouter(tags=["link-budget"])


class ModCodInfo(BaseModel):
    modulation: str
    fec_rate: str
    spectral_efficiency: float
    ideal_es_n0_db: float


@router.post("/link-budget", response_model=LinkBudgetResponse)
def post_link_budget(request: LinkBudgetRequest) -> LinkBudgetResponse:
    """Calculate a satellite downlink budget."""
    try:
        return calculate_link_budget(request)
    except ValueError as exc:
        # Физически недопустимый сценарий (спутник за горизонтом, угол < 5° и т.п.)
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/modcods", response_model=list[ModCodInfo])
def list_modcods() -> list[ModCodInfo]:
    """List supported DVB-S2 ModCods (ETSI EN 302 307-1)."""
    return [
        ModCodInfo(
            modulation=modulation,
            fec_rate=fec_rate,
            spectral_efficiency=spec.spectral_efficiency,
            ideal_es_n0_db=spec.ideal_es_n0_db,
        )
        for (modulation, fec_rate), spec in DVBS2_MODCODS.items()
    ]
