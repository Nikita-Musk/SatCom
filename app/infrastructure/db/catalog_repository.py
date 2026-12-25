from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.domain.catalog import (
    CatalogSatellite,
    Country,
    Place,
    PlaceMatch,
    SatelliteProfile,
    country_matches,
    name_words,
    normalize_name,
    search_key,
    split_city_country,
)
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


# Сколько кандидатов на одно место в ответе берётся из базы перед окончательной сортировкой
SEARCH_POOL_PER_LIMIT = 10


def _rank(row: PlaceRow, needle: str) -> int:
    """0 — название совпало целиком, 1 — с запроса начинается, 2 — с него начинается слово названия, 3 — просто вхождение."""
    names = (row.name_en, row.name)
    if any(normalize_name(n) == needle for n in names):
        return 0
    if any(normalize_name(n).startswith(needle) for n in names):
        return 1
    if any(w.startswith(needle) for n in names for w in name_words(n)):
        return 2
    return 3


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

    def search(self, query: str, country_iso: str | None = None, limit: int = 20) -> list[PlaceMatch]:
        city, typed_country = split_city_country(query)
        needle = normalize_name(city)
        if not needle:
            return []
        scope = select(PlaceRow)
        if country_iso:
            scope = scope.where(PlaceRow.country_iso == country_iso.upper())
        if typed_country is not None and normalize_name(typed_country):
            wanted = [c.iso for c in self.countries() if country_matches(c, typed_country)]
            if wanted:
                scope = scope.where(PlaceRow.country_iso.in_(wanted))
            else:  # после запятой не страна, а часть названия («Washington, D.C.»): ищется весь текст
                needle = normalize_name(query)
        # сначала названия, которые с запроса начинаются (английское — начало ключа, русское — после пробела), затем
        # остальные вхождения; в каждой группе — крупные города, окончательный порядок задаёт _rank
        starts = or_(PlaceRow.search_key.startswith(needle, autoescape=True), PlaceRow.search_key.contains(f" {needle}", autoescape=True))
        pool = SEARCH_POOL_PER_LIMIT * limit
        rows = list(self._session.scalars(scope.where(starts).order_by(PlaceRow.population.desc()).limit(pool)))
        if len(rows) < pool:
            seen = [r.id for r in rows]
            rest = scope.where(PlaceRow.search_key.contains(needle, autoescape=True), PlaceRow.id.not_in(seen))
            rows += self._session.scalars(rest.order_by(PlaceRow.population.desc()).limit(pool - len(rows)))
        countries = {r.iso: r.name_en for r in self._session.scalars(select(CountryRow))}
        best = sorted(rows, key=lambda r: (_rank(r, needle), -r.population, r.name_en.casefold()))[:limit]
        return [PlaceMatch(_place(r), countries.get(r.country_iso, r.country_iso)) for r in best]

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
                search_key=search_key(p),
            )
            for p in places
        )
        self._session.commit()
        return len(places)
