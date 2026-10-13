from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.api.dependencies import get_catalog, get_extended_catalog
from app.calculations.dvbs2x import DVBS2X_MODCODS, plframe_efficiency
from app.domain.waveform import ModCodCatalog

router = APIRouter(tags=["modcods"])


class ModCodInfo(BaseModel):
    modulation: str
    fec_rate: str
    spectral_efficiency: float
    ideal_es_n0_db: float
    csat_hard_limiter_db: float | None = None
    plframe_efficiency: float | None = None
    plframe_efficiency_pilots: float | None = None


@router.get("/modcods", response_model=list[ModCodInfo])
def list_modcods(
    standard: Literal["DVB-S2", "DVB-S2X"] = Query("DVB-S2", description="DVB-S2X is a superset of DVB-S2"),
    s2: ModCodCatalog = Depends(get_catalog),
    s2x: ModCodCatalog = Depends(get_extended_catalog),
) -> list[ModCodInfo]:
    """ModCods of the standard (ETSI EN 302 307-1 for DVB-S2, EN 302 307-2 for DVB-S2X), normal FECFRAME."""
    result = []
    for m in (s2x if standard == "DVB-S2X" else s2).all():
        bits = DVBS2X_MODCODS[(m.modulation, m.fec_rate)].bits_per_symbol
        result.append(
            ModCodInfo(
                modulation=m.modulation,
                fec_rate=m.fec_rate,
                spectral_efficiency=m.spectral_efficiency,
                ideal_es_n0_db=m.ideal_es_n0_db,
                csat_hard_limiter_db=m.csat_hard_limiter_db,
                plframe_efficiency=_round(plframe_efficiency(bits, pilots=False)),
                plframe_efficiency_pilots=_round(plframe_efficiency(bits, pilots=True)),
            )
        )
    return result


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 5)
