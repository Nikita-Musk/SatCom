"""Reference catalogues: geostationary satellites and the places where stations can stand."""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

# Спутник считается стоящим на точке, если наклонение мало и он почти не дрейфует по долготе
STABLE_MAX_INCLINATION_DEG = 3.0
STABLE_MAX_DRIFT_DEG_PER_DAY = 0.05


@dataclass(frozen=True)
class CatalogSatellite:
    norad_id: int
    name: str
    longitude_deg: float
    inclination_deg: float
    drift_deg_per_day: float
    epoch: datetime
    source: str = ""
    id: int | None = None

    @property
    def is_station_kept(self) -> bool:
        """Holds its slot (small inclination and drift): a real neighbour; the rest are drifting or retired."""
        return (
            abs(self.inclination_deg) <= STABLE_MAX_INCLINATION_DEG
            and abs(self.drift_deg_per_day) <= STABLE_MAX_DRIFT_DEG_PER_DAY
        )


@dataclass(frozen=True)
class Country:
    iso: str
    name: str  # на русском, если есть перевод
    name_en: str
    continent: str  # EU, AS, AF


@dataclass(frozen=True)
class Place:
    geoname_id: int
    country_iso: str
    name: str
    name_en: str
    latitude_deg: float
    longitude_deg: float
    elevation_m: float | None
    population: int
    id: int | None = None


class SatelliteCatalog(Protocol):
    def search(self, query: str = "", station_kept_only: bool = True, limit: int = 200) -> list[CatalogSatellite]: ...

    def get(self, satellite_id: int) -> CatalogSatellite | None: ...

    def replace_all(self, satellites: list[CatalogSatellite]) -> int: ...


class PlaceCatalog(Protocol):
    def countries(self) -> list[Country]: ...

    def places(self, country_iso: str, query: str = "", limit: int = 500) -> list[Place]: ...

    def get_place(self, place_id: int) -> Place | None: ...

    def replace_all(self, countries: list[Country], places: list[Place]) -> int: ...
