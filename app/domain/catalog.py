"""Reference catalogues: geostationary satellites and the places where stations can stand."""
import re
import unicodedata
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


# Апострофы транслитерации (Al’met’yevsk, Cox’s Bāzār): при поиске их нет, буквы по обе стороны идут слитно
APOSTROPHES = "'’‘ʼʹʻ`´"


def normalize_name(text: str) -> str:
    """
    A name as the search compares it: lower case, without diacritics (ā = a), ё = е, without apostrophes, spaces,
    hyphens and other punctuation — «Al’met’yevsk», «almetyevsk», «Saint-Petersburg» and «saintpetersburg» match.
    """
    decomposed = unicodedata.normalize("NFKD", text.casefold().replace("ё", "е"))
    return "".join(ch for ch in decomposed if ch.isalnum())


def name_words(text: str) -> list[str]:
    """The words of a name, each normalised; an apostrophe joins the letters around it, it does not split the word."""
    joined = text.translate({ord(a): None for a in APOSTROPHES})
    return [w for w in (normalize_name(part) for part in re.split(r"[\W_]+", joined)) if w]


def split_city_country(query: str) -> tuple[str, str | None]:
    """«Moscow, US» → ("Moscow", "US"): after the last comma the country (its name in English or Russian, or the ISO code)."""
    city, comma, country = query.rpartition(",")
    return (city, country) if comma and normalize_name(city) else (query, None)


def country_matches(country: "Country", typed: str) -> bool:
    """The country the user typed after the comma: the ISO code, or the beginning of the English or Russian name."""
    needle = normalize_name(typed)
    return bool(needle) and (needle == country.iso.casefold() or any(normalize_name(n).startswith(needle) for n in (country.name_en, country.name)))


def search_key(place: "Place") -> str:
    """The stored search key of a place: its English and Russian names normalised, separated by a space."""
    return f"{normalize_name(place.name_en)} {normalize_name(place.name)}"


@dataclass(frozen=True)
class PlaceMatch:
    """A place found by the search with the country it lies in."""

    place: Place
    country_name_en: str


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

    def search(self, query: str, country_iso: str | None = None, limit: int = 20) -> list[PlaceMatch]:
        """
        Places whose name contains the query (see `normalize_name`), the best match and the largest city first; a country
        after a comma narrows it («moscow, us», «москва, россия»), as does `country_iso`.
        """
        ...

    def get_place(self, place_id: int) -> Place | None: ...

    def replace_all(self, countries: list[Country], places: list[Place]) -> int: ...
