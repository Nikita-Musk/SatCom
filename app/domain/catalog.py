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
class SatelliteProfile:
    """
    What the program knows about a satellite beyond its slot: the transponder parameters entered once
    (from an operator's data or a coverage map) and offered again whenever the satellite is chosen.
    Beam-dependent values (G/T, EIRP) are those towards the place they were taken for.
    """

    satellite_id: int
    sfd_reference_dbw_m2: float | None = None
    g_over_t_uplink_db_k: float | None = None
    eirp_saturation_dbw: float | None = None
    bandwidth_mhz: float | None = None
    transponder_type: str | None = None
    g_over_t_reference_db_k: float | None = None
    attenuator_pad_db: float | None = None
    ibo_total_db: float | None = None
    obo_total_db: float | None = None
    c_over_im_db: float | None = None
    note: str = ""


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

    def replace_all(self, satellites: list[CatalogSatellite]) -> int:
        """Bring the catalogue up to date: known satellites keep their ids (and profiles), new ones are added."""
        ...

    def profiles(self) -> dict[int, SatelliteProfile]: ...

    def save_profile(self, profile: SatelliteProfile) -> SatelliteProfile | None:
        """Store the profile; None if there is no such satellite."""
        ...

    def delete_profile(self, satellite_id: int) -> bool: ...


class PlaceCatalog(Protocol):
    def countries(self) -> list[Country]: ...

    def places(self, country_iso: str, query: str = "", limit: int = 5000) -> list[Place]: ...

    def get_place(self, place_id: int) -> Place | None: ...

    def replace_all(self, countries: list[Country], places: list[Place]) -> int: ...
