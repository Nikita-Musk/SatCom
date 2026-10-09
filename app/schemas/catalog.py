from pydantic import BaseModel


class SatelliteInfo(BaseModel):
    id: int
    name: str
    norad_id: int
    longitude_deg: float
    inclination_deg: float
    drift_deg_per_day: float
    station_kept: bool


class CountryInfo(BaseModel):
    iso: str
    name: str
    name_en: str
    continent: str


class PlaceInfo(BaseModel):
    id: int
    name: str
    name_en: str
    latitude_deg: float
    longitude_deg: float
    elevation_m: float | None
    population: int
