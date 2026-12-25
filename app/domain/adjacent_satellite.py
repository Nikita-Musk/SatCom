"""
Interference from neighbouring geostationary satellite networks, as Csat/ASIo densities.

Seen from an earth station the neighbour sits at a small angle from the wanted satellite. The
station antenna's pattern (ITU-R S.580-6 or S.465-6; S.731-1 when the neighbour uses the opposite
polarization) says how much weaker the neighbour's signal is received (downlink) and how much
weaker the station's signal reaches the neighbour's network — and, by reciprocity, how much weaker
a station of the neighbour network, pointed at its own satellite, is heard by the wanted one (uplink).
The neighbour network is assumed to be of the same class as the wanted one (equal saturated carrier
power, the same band) unless told otherwise.
"""
import math
from dataclasses import dataclass
from typing import Literal

from app.calculations.antenna_patterns import s465_gain_dbi, s580_gain_dbi, s731_cross_polar_gain_dbi
from app.calculations.cn import combine_cn_db
from app.calculations.geometry import calculate_link_geometry, calculate_satellite_separation
from app.calculations.interference import adjacent_satellite_density_dbhz, spectral_overlap_fraction
from app.domain.carrier_budget import StationSite
from app.domain.units import Frequency
from app.validation.validators import validate_finite, validate_range

PATTERNS = ("ITU-R S.580-6", "ITU-R S.465-6")
# Типовое разнесение GEO-спутников одной полосы (регуляторная норма 2°): когда соседи не перечислены, помеху считают от двух
# сетей того же класса на ±2°. Реальные соседи (по каталогу — только положения, полосы и покрытия в нём нет) вводятся списком
NOMINAL_ORBITAL_SPACING_DEG = 2.0
MIN_SEPARATION_DEG = 0.01  # ближе — это один и тот же слот

Leg = Literal["uplink", "downlink"]


@dataclass(frozen=True)
class AdjacentSatellite:
    name: str
    longitude_deg: float
    power_offset_db: float = 0.0  # насколько несущая соседа в насыщении сильнее нашей (<0 — слабее)
    bandwidth: Frequency | None = None  # None: как у нашего транспондера
    center_offset_hz: float = 0.0
    orthogonal_polarization: bool = False
    nominal: bool = False  # типовой сосед на стандартном разнесении, а не реальный спутник из списка

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Adjacent satellite name must not be empty")
        validate_range(self.longitude_deg, -180.0, 180.0, "longitude_deg")
        validate_finite(power_offset_db=self.power_offset_db, center_offset_hz=self.center_offset_hz)


@dataclass(frozen=True)
class AdjacentLegAssessment:
    """What one neighbour does on one leg."""

    visible: bool  # False: сосед ниже горизонта станции, помехи нет
    separation_deg: float
    discrimination_db: float
    overlap_fraction: float
    density_dbhz: float  # Csat/ASIo, +inf — помехи нет


@dataclass(frozen=True)
class AdjacentSatelliteAssessment:
    satellite: AdjacentSatellite
    pattern: str
    uplink: AdjacentLegAssessment
    downlink: AdjacentLegAssessment


def _off_axis_gain_dbi(pattern: str, site: StationSite, separation_deg: float, orthogonal: bool) -> float:
    d_over_lambda = site.antenna.d_over_lambda(site.frequency)
    if orthogonal:
        return s731_cross_polar_gain_dbi(separation_deg, d_over_lambda, site.gain_dbi)
    envelope = s580_gain_dbi if pattern == "ITU-R S.580-6" else s465_gain_dbi
    return envelope(separation_deg, d_over_lambda, site.gain_dbi)


def assess_leg(
    leg: Leg,
    neighbour: AdjacentSatellite,
    site: StationSite,
    own_longitude_deg: float,
    own_bandwidth: Frequency,
    pattern: str = PATTERNS[0],
) -> AdjacentLegAssessment:
    if pattern not in PATTERNS:
        raise ValueError(f"Unknown antenna pattern '{pattern}'. Available: {PATTERNS}")
    place = site.location
    separation = calculate_satellite_separation(
        place.latitude_deg, place.longitude_deg, own_longitude_deg, neighbour.longitude_deg,
        station_alt_km=place.altitude.km,
    )
    if separation.angle_deg < MIN_SEPARATION_DEG:
        raise ValueError(f"'{neighbour.name}' ({neighbour.longitude_deg}°) is in the same slot as the wanted satellite")
    visible = calculate_link_geometry(
        place.latitude_deg, place.longitude_deg, neighbour.longitude_deg, station_alt_km=place.altitude.km
    ).elevation_deg > 0
    if not visible:
        return AdjacentLegAssessment(False, separation.angle_deg, math.inf, 0.0, math.inf)

    bandwidth = neighbour.bandwidth or own_bandwidth
    overlap = spectral_overlap_fraction(own_bandwidth.hz, bandwidth.hz, neighbour.center_offset_hz)
    discrimination = site.gain_dbi - _off_axis_gain_dbi(pattern, site, separation.angle_deg, neighbour.orthogonal_polarization)
    path_difference = 20 * math.log10(separation.second_range_km / separation.first_range_km) if leg == "downlink" else 0.0
    return AdjacentLegAssessment(
        True,
        separation.angle_deg,
        discrimination,
        overlap,
        adjacent_satellite_density_dbhz(bandwidth.hz, discrimination, path_difference, neighbour.power_offset_db, overlap),
    )


def assess(
    neighbour: AdjacentSatellite,
    uplink_site: StationSite,
    downlink_site: StationSite,
    own_longitude_deg: float,
    own_bandwidth: Frequency,
    pattern: str = PATTERNS[0],
) -> AdjacentSatelliteAssessment:
    return AdjacentSatelliteAssessment(
        neighbour,
        pattern,
        assess_leg("uplink", neighbour, uplink_site, own_longitude_deg, own_bandwidth, pattern),
        assess_leg("downlink", neighbour, downlink_site, own_longitude_deg, own_bandwidth, pattern),
    )


def combined_density_dbhz(densities: list[float]) -> float:
    """Csat/ASIo of several neighbours (and any manual value) together; +inf when there is none."""
    if not densities:
        return math.inf
    return densities[0] if len(densities) == 1 else combine_cn_db(*densities)
