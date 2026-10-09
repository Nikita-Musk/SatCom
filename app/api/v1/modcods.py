from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.dependencies import get_catalog
from app.domain.waveform import ModCodCatalog

router = APIRouter(tags=["modcods"])


class ModCodInfo(BaseModel):
    modulation: str
    fec_rate: str
    spectral_efficiency: float
    ideal_es_n0_db: float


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
