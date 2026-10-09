from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.domain.catalog import CatalogSatellite, Country, Place
from app.infrastructure.db.models import CountryRow, PlaceRow, SatelliteRow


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
        self._session.execute(delete(SatelliteRow))
        self._session.add_all(
            SatelliteRow(
                norad_id=s.norad_id,
                name=s.name,
                longitude_deg=s.longitude_deg,
                inclination_deg=s.inclination_deg,
                drift_deg_per_day=s.drift_deg_per_day,
                epoch=s.epoch,
                source=s.source,
            )
            for s in satellites
        )
        self._session.commit()
        return len(satellites)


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
        rows = self._session.scalars(select(CountryRow).order_by(CountryRow.name))
        return [Country(r.iso, r.name, r.name_en, r.continent) for r in rows]

    def places(self, country_iso: str, query: str = "", limit: int = 500) -> list[Place]:
        # Фильтр в Python: lower() в SQLite не понимает кириллицу, а городов в стране от десятков до сотен
        rows = self._session.scalars(
            select(PlaceRow).where(PlaceRow.country_iso == country_iso.upper()).order_by(PlaceRow.name)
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
