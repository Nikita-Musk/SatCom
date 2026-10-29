from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.domain.catalog import CatalogSatellite, Country, Place, SatelliteProfile
from app.infrastructure.db.models import CountryRow, PlaceRow, SatelliteProfileRow, SatelliteRow


def _satellite(row: SatelliteRow) -> CatalogSatellite:
    return CatalogSatellite(
        id=row.id,
        norad_id=row.norad_id,
        name=row.name,
        longitude_deg=row.longitude_deg,
        inclination_deg=row.inclination_deg,
        drift_deg_per_day=row.drift_deg_per_day,
        epoch=row.epoch,
        source=row.source,
    )


class SqlAlchemySatelliteCatalog:
    def __init__(self, session: Session) -> None:
        self._session = session

    def search(self, query: str = "", station_kept_only: bool = True, limit: int = 200) -> list[CatalogSatellite]:
        statement = select(SatelliteRow).order_by(SatelliteRow.longitude_deg, SatelliteRow.name)
        needle = query.strip().casefold()
        found = [_satellite(r) for r in self._session.scalars(statement) if not needle or needle in r.name.casefold()]
        if station_kept_only:
            found = [s for s in found if s.is_station_kept]
        return found[:limit]

    def get(self, satellite_id: int) -> CatalogSatellite | None:
        row = self._session.get(SatelliteRow, satellite_id)
        return _satellite(row) if row else None

    def replace_all(self, satellites: list[CatalogSatellite]) -> int:
        existing = {row.norad_id: row for row in self._session.scalars(select(SatelliteRow))}
        for s in satellites:
            row = existing.get(s.norad_id)
            if row is None:
                row = SatelliteRow(norad_id=s.norad_id)
                self._session.add(row)
            row.name = s.name
            row.longitude_deg = s.longitude_deg
            row.inclination_deg = s.inclination_deg
            row.drift_deg_per_day = s.drift_deg_per_day
            row.epoch = s.epoch
            row.source = s.source
        self._session.commit()
        return len(satellites)

    def profiles(self) -> dict[int, SatelliteProfile]:
        return {r.satellite_id: _profile(r) for r in self._session.scalars(select(SatelliteProfileRow))}

    def save_profile(self, profile: SatelliteProfile) -> SatelliteProfile | None:
        if self._session.get(SatelliteRow, profile.satellite_id) is None:
            return None
        row = self._session.scalars(
            select(SatelliteProfileRow).where(SatelliteProfileRow.satellite_id == profile.satellite_id)
        ).first()
        if row is None:
            row = SatelliteProfileRow(satellite_id=profile.satellite_id)
            self._session.add(row)
        for name in _PROFILE_FIELDS:
            setattr(row, name, getattr(profile, name))
        self._session.commit()
        return _profile(row)

    def delete_profile(self, satellite_id: int) -> bool:
        row = self._session.scalars(
            select(SatelliteProfileRow).where(SatelliteProfileRow.satellite_id == satellite_id)
        ).first()
        if row is None:
            return False
        self._session.delete(row)
        self._session.commit()
        return True


_PROFILE_FIELDS = (
    "sfd_reference_dbw_m2",
    "g_over_t_uplink_db_k",
    "eirp_saturation_dbw",
    "bandwidth_mhz",
    "transponder_type",
    "g_over_t_reference_db_k",
    "attenuator_pad_db",
    "ibo_total_db",
    "obo_total_db",
    "c_over_im_db",
    "note",
)


def _profile(row: SatelliteProfileRow) -> SatelliteProfile:
    return SatelliteProfile(satellite_id=row.satellite_id, **{name: getattr(row, name) for name in _PROFILE_FIELDS})


def _place(row: PlaceRow) -> Place:
    return Place(
        id=row.id,
        geoname_id=row.geoname_id,
        country_iso=row.country_iso,
        name=row.name,
        name_en=row.name_en,
        latitude_deg=row.latitude_deg,
        longitude_deg=row.longitude_deg,
        elevation_m=row.elevation_m,
        population=row.population,
    )


class SqlAlchemyPlaceCatalog:
    def __init__(self, session: Session) -> None:
        self._session = session

    def countries(self) -> list[Country]:
        # списки в интерфейсе — на английском, поэтому и порядок по английскому названию
        rows = sorted(self._session.scalars(select(CountryRow)), key=lambda r: r.name_en.casefold())
        return [Country(r.iso, r.name, r.name_en, r.continent) for r in rows]

    def places(self, country_iso: str, query: str = "", limit: int = 5000) -> list[Place]:
        # Фильтр в Python: lower() в SQLite не понимает кириллицу, а городов в стране от десятков до сотен
        # порядок без учёта регистра: «gorod Solnetchnogorsk» стоит на «g», а не после всех заглавных
        rows = sorted(
            self._session.scalars(select(PlaceRow).where(PlaceRow.country_iso == country_iso.upper())),
            key=lambda r: r.name_en.casefold(),
        )
        needle = query.strip().casefold()
        found = [_place(r) for r in rows if not needle or needle in r.name.casefold() or needle in r.name_en.casefold()]
        return found[:limit]

    def get_place(self, place_id: int) -> Place | None:
        row = self._session.get(PlaceRow, place_id)
        return _place(row) if row else None

    def replace_all(self, countries: list[Country], places: list[Place]) -> int:
        self._session.execute(delete(PlaceRow))
        self._session.execute(delete(CountryRow))
        self._session.add_all(CountryRow(iso=c.iso, name=c.name, name_en=c.name_en, continent=c.continent) for c in countries)
        self._session.flush()
        self._session.add_all(
            PlaceRow(
                geoname_id=p.geoname_id,
                country_iso=p.country_iso,
                name=p.name,
                name_en=p.name_en,
                latitude_deg=p.latitude_deg,
                longitude_deg=p.longitude_deg,
                elevation_m=p.elevation_m,
                population=p.population,
            )
            for p in places
        )
        self._session.commit()
        return len(places)
