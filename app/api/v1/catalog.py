from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.api.dependencies import get_place_catalog, get_satellite_catalog
from app.domain.catalog import Place, PlaceCatalog, SatelliteCatalog, SatelliteProfile
from app.schemas.catalog import CountryInfo, NeighbourCandidate, PlaceInfo, PlaceMatchInfo, SatelliteInfo, SatelliteProfileData

router = APIRouter(tags=["catalog"])

# Ближе этого — тот же слот (сам спутник, который считаем)
SAME_SLOT_DEG = 0.05


def _place_info(p: Place) -> PlaceInfo:
    return PlaceInfo(
        id=p.id or 0,
        name=p.name,
        name_en=p.name_en,
        latitude_deg=p.latitude_deg,
        longitude_deg=p.longitude_deg,
        elevation_m=p.elevation_m,
        population=p.population,
    )


def _profile_data(profile: SatelliteProfile) -> SatelliteProfileData:
    data = {k: v for k, v in profile.__dict__.items() if k != "satellite_id"}
    return SatelliteProfileData(**data)


@router.get("/satellites", response_model=list[SatelliteInfo])
def list_satellites(
    q: str = Query("", description="Part of the name"),
    all: bool = Query(False, description="Include drifting and inclined-orbit objects"),
    limit: int = Query(300, ge=1, le=1000),
    catalog: SatelliteCatalog = Depends(get_satellite_catalog),
) -> list[SatelliteInfo]:
    """Geostationary satellites by longitude; by default only those that hold their slot."""
    profiles = catalog.profiles()
    return [
        SatelliteInfo(
            id=s.id or 0,
            name=s.name,
            norad_id=s.norad_id,
            longitude_deg=s.longitude_deg,
            inclination_deg=s.inclination_deg,
            drift_deg_per_day=s.drift_deg_per_day,
            station_kept=s.is_station_kept,
            profile=_profile_data(profiles[s.id]) if s.id in profiles else None,
        )
        for s in catalog.search(q, station_kept_only=not all, limit=limit)
    ]


@router.get("/satellites/neighbours", response_model=list[NeighbourCandidate])
def satellite_neighbours(
    longitude_deg: float = Query(..., ge=-180, le=180, description="Slot of the wanted satellite"),
    window_deg: float = Query(6.0, gt=0, le=30, description="How far along the orbit to look, each side"),
    limit: int = Query(40, ge=1, le=200),
    catalog: SatelliteCatalog = Depends(get_satellite_catalog),
) -> list[NeighbourCandidate]:
    """
    Satellites that hold their slot near the given one, nearest first: candidates for the list of neighbours of a
    budget. The catalogue has no bands and no coverage, so which of them really interfere is for the user to decide.
    """
    found = []
    for s in catalog.search("", station_kept_only=True, limit=1000):
        offset = (s.longitude_deg - longitude_deg + 180.0) % 360.0 - 180.0
        if SAME_SLOT_DEG <= abs(offset) <= window_deg:
            found.append(
                NeighbourCandidate(
                    id=s.id or 0,
                    name=s.name,
                    norad_id=s.norad_id,
                    longitude_deg=s.longitude_deg,
                    separation_deg=round(abs(offset), 3),
                    east=offset > 0,
                )
            )
    return sorted(found, key=lambda n: n.separation_deg)[:limit]


@router.put("/satellites/{satellite_id}/profile", response_model=SatelliteProfileData)
def save_satellite_profile(
    satellite_id: int, body: SatelliteProfileData, catalog: SatelliteCatalog = Depends(get_satellite_catalog)
) -> SatelliteProfileData:
    """Remember the transponder parameters of a satellite: they are filled in whenever it is chosen."""
    saved = catalog.save_profile(SatelliteProfile(satellite_id=satellite_id, **body.model_dump()))
    if saved is None:
        raise HTTPException(status_code=404, detail=f"Satellite {satellite_id} not found")
    return _profile_data(saved)


@router.delete("/satellites/{satellite_id}/profile", status_code=204)
def delete_satellite_profile(satellite_id: int, catalog: SatelliteCatalog = Depends(get_satellite_catalog)) -> Response:
    if not catalog.delete_profile(satellite_id):
        raise HTTPException(status_code=404, detail=f"Satellite {satellite_id} has no saved parameters")
    return Response(status_code=204)


@router.get("/countries", response_model=list[CountryInfo])
def list_countries(catalog: PlaceCatalog = Depends(get_place_catalog)) -> list[CountryInfo]:
    """Countries of Europe, Asia and Africa."""
    return [CountryInfo(iso=c.iso, name=c.name, name_en=c.name_en, continent=c.continent) for c in catalog.countries()]


@router.get("/countries/{iso}/places", response_model=list[PlaceInfo])
def list_places(
    iso: str,
    q: str = Query("", description="Part of the city name (Russian or English)"),
    # вся страна целиком: в списке по алфавиту обрезка теряла бы города в конце (больше всего — 3780 у Индии)
    limit: int = Query(5000, ge=1, le=5000),
    catalog: PlaceCatalog = Depends(get_place_catalog),
) -> list[PlaceInfo]:
    """Cities of the country with their coordinates."""
    if len(iso) != 2 or not iso.isalpha():
        raise HTTPException(status_code=422, detail="Country code must be two letters (ISO 3166-1 alpha-2)")
    return [_place_info(p) for p in catalog.places(iso, q, limit)]


@router.get("/places/search", response_model=list[PlaceMatchInfo])
def search_places(
    q: str = Query(
        ...,
        description="Part of the name in English or Russian; case, diacritics, apostrophes, spaces and hyphens do not matter; "
        "a country after a comma narrows it (its name or ISO code: «moscow, us», «москва, россия»)",
    ),
    country: str | None = Query(None, description="Only this country (ISO 3166-1 alpha-2)"),
    limit: int = Query(20, ge=1, le=100),
    catalog: PlaceCatalog = Depends(get_place_catalog),
) -> list[PlaceMatchInfo]:
    """Cities of the whole world as you type: the exact name first, then names that start with it, then the largest cities."""
    if country is not None and (len(country) != 2 or not country.isalpha()):
        raise HTTPException(status_code=422, detail="Country code must be two letters (ISO 3166-1 alpha-2)")
    return [
        PlaceMatchInfo(**_place_info(m.place).model_dump(), country_iso=m.place.country_iso, country_name_en=m.country_name_en)
        for m in catalog.search(q, country, limit)
    ]
