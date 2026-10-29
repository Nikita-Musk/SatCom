from typing import Literal

from pydantic import BaseModel, Field


class SatelliteProfileData(BaseModel):
    """Transponder parameters of a satellite; whatever is empty is simply not offered when the satellite is chosen."""

    sfd_reference_dbw_m2: float | None = None
    g_over_t_uplink_db_k: float | None = None
    eirp_saturation_dbw: float | None = None
    bandwidth_mhz: float | None = Field(None, gt=0)
    transponder_type: Literal["TWTA", "LTWTA", "SSPA"] | None = None
    g_over_t_reference_db_k: float | None = None
    attenuator_pad_db: float | None = Field(None, ge=0)
    ibo_total_db: float | None = Field(None, ge=0)
    obo_total_db: float | None = Field(None, ge=0)
    c_over_im_db: float | None = None
    note: str = Field("", max_length=1000)


class SatelliteInfo(BaseModel):
    id: int
    name: str
    norad_id: int
    longitude_deg: float
    inclination_deg: float
    drift_deg_per_day: float
    station_kept: bool
    profile: SatelliteProfileData | None = None


class NeighbourCandidate(BaseModel):
    """A catalogue satellite near a slot: a possible interferer (the catalogue knows slots, not bands or coverage)."""

    id: int
    name: str
    norad_id: int
    longitude_deg: float
    separation_deg: float = Field(description="Distance along the orbit, always positive")
    east: bool = Field(description="Stands east of the slot")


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


class PlaceMatchInfo(PlaceInfo):
    """A city found by the search, with its country."""

    country_iso: str
    country_name_en: str
