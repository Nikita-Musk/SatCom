from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.dependencies import get_catalog, get_use_case
from app.application.calculate_link_budget import CalculateLinkBudget
from app.domain.waveform import ModCodCatalog
from app.schemas.link_budget import LinkBudgetRequest, LinkBudgetResponse

router = APIRouter(tags=["link-budget"])


class ModCodInfo(BaseModel):
    modulation: str
    fec_rate: str
    spectral_efficiency: float
    ideal_es_n0_db: float


@router.post("/link-budget", response_model=LinkBudgetResponse)
def post_link_budget(
    request: LinkBudgetRequest,
    use_case: CalculateLinkBudget = Depends(get_use_case),
) -> LinkBudgetResponse:
    """Calculate an end-to-end (uplink + downlink) satellite link budget."""
    try:
        return use_case.execute(request)
    except ValueError as exc:
        # Физически недопустимый сценарий (спутник за горизонтом, угол < 5° и т.п.)
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/modcods", response_model=list[ModCodInfo])
def list_modcods(catalog: ModCodCatalog = Depends(get_catalog)) -> list[ModCodInfo]:
    """List available ModCods (currently the DVB-S2 standard, ETSI EN 302 307-1)."""
    return [
        ModCodInfo(
            modulation=m.modulation,
            fec_rate=m.fec_rate,
            spectral_efficiency=m.spectral_efficiency,
            ideal_es_n0_db=m.ideal_es_n0_db,
        )
        for m in catalog.all()
    ]
