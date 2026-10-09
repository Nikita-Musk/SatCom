from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.dependencies import get_place_catalog, get_satellite_catalog
from app.domain.catalog import PlaceCatalog, SatelliteCatalog
from app.schemas.catalog import CountryInfo, PlaceInfo, SatelliteInfo

router = APIRouter(tags=["catalog"])


@router.get("/satellites", response_model=list[SatelliteInfo])
def list_satellites(
    q: str = Query("", description="Part of the name"),
    all: bool = Query(False, description="Include drifting and inclined-orbit objects"),
    limit: int = Query(300, ge=1, le=1000),
    catalog: SatelliteCatalog = Depends(get_satellite_catalog),
) -> list[SatelliteInfo]:
    """Geostationary satellites by longitude; by default only those that hold their slot."""
    return [
        SatelliteInfo(
            id=s.id or 0,
            name=s.name,
            norad_id=s.norad_id,
            longitude_deg=s.longitude_deg,
            inclination_deg=s.inclination_deg,
            drift_deg_per_day=s.drift_deg_per_day,
            station_kept=s.is_station_kept,
        )
        for s in catalog.search(q, station_kept_only=not all, limit=limit)
    ]


@router.get("/countries", response_model=list[CountryInfo])
def list_countries(catalog: PlaceCatalog = Depends(get_place_catalog)) -> list[CountryInfo]:
    """Countries of Europe, Asia and Africa."""
    return [CountryInfo(iso=c.iso, name=c.name, name_en=c.name_en, continent=c.continent) for c in catalog.countries()]


@router.get("/countries/{iso}/places", response_model=list[PlaceInfo])
def list_places(
    iso: str,
    q: str = Query("", description="Part of the city name (Russian or English)"),
    limit: int = Query(500, ge=1, le=2000),
    catalog: PlaceCatalog = Depends(get_place_catalog),
) -> list[PlaceInfo]:
    """Cities of the country with their coordinates."""
    if len(iso) != 2 or not iso.isalpha():
        raise HTTPException(status_code=422, detail="Country code must be two letters (ISO 3166-1 alpha-2)")
    return [
        PlaceInfo(
            id=p.id or 0,
            name=p.name,
            name_en=p.name_en,
            latitude_deg=p.latitude_deg,
            longitude_deg=p.longitude_deg,
            elevation_m=p.elevation_m,
            population=p.population,
        )
        for p in catalog.places(iso, q, limit)
    ]
