from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.dependencies import get_modem_repository
from app.api.v1.link_budget import ModCodInfo
from app.domain.modem import ModemRepository

router = APIRouter(tags=["modems"])


class ModemInfo(BaseModel):
    id: int
    name: str
    manufacturer: str
    source: str
    modcod_count: int
    min_symbol_rate_msps: float | None
    max_symbol_rate_msps: float | None


def _msps(value: float | None) -> float | None:
    return None if value is None else value / 1e6


@router.get("/modems", response_model=list[ModemInfo])
def list_modems(repository: ModemRepository = Depends(get_modem_repository)) -> list[ModemInfo]:
    """Modems available in the catalog."""
    return [
        ModemInfo(
            id=m.id or 0,
            name=m.name,
            manufacturer=m.manufacturer,
            source=m.source,
            modcod_count=len(m.modcods),
            min_symbol_rate_msps=_msps(m.min_symbol_rate_sps),
            max_symbol_rate_msps=_msps(m.max_symbol_rate_sps),
        )
        for m in repository.list_modems()
    ]


@router.get("/modems/{modem_id}/modcods", response_model=list[ModCodInfo])
def list_modem_modcods(
    modem_id: int, repository: ModemRepository = Depends(get_modem_repository)
) -> list[ModCodInfo]:
    """ModCods supported by one modem, with that modem's own thresholds."""
    modem = repository.get(modem_id)
    if modem is None:
        raise HTTPException(status_code=404, detail=f"Modem with id {modem_id} not found")
    return [
        ModCodInfo(
            modulation=m.modulation,
            fec_rate=m.fec_rate,
            spectral_efficiency=m.spectral_efficiency,
            ideal_es_n0_db=m.ideal_es_n0_db,
        )
        for m in modem.modcods
    ]
