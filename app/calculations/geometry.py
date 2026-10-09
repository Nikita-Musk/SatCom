"""
Look angles between a ground station and a geostationary satellite on the WGS84 ellipsoid.

The station is converted from geodetic coordinates to Earth-centred (ECEF) coordinates,
the satellite is placed on the equatorial plane at the given orbital radius, and the
station-to-satellite vector is rotated into the local East-North-Up frame.
"""
import math
from typing import NamedTuple

from app.calculations.constants import (
    BELINTERSAT_LON_DEG,
    GEO_ALTITUDE_KM,
    LIGHT_SPEED_KM_S,
    WGS84_A_KM,
    WGS84_F,
)
from app.validation.validators import validate_finite, validate_non_negative, validate_range


class SatelliteGeometry(NamedTuple):
    slant_range_km: float
    elevation_deg: float
    azimuth_deg: float  # от севера по часовой стрелке, 0–360
    propagation_delay_ms: float


def _geodetic_to_ecef_km(lat_rad: float, lon_rad: float, altitude_km: float) -> tuple[float, float, float]:
    """Convert geodetic latitude/longitude/height above the ellipsoid to ECEF (km)."""
    e2 = WGS84_F * (2 - WGS84_F)
    prime_vertical = WGS84_A_KM / math.sqrt(1 - e2 * math.sin(lat_rad) ** 2)
    x = (prime_vertical + altitude_km) * math.cos(lat_rad) * math.cos(lon_rad)
    y = (prime_vertical + altitude_km) * math.cos(lat_rad) * math.sin(lon_rad)
    z = (prime_vertical * (1 - e2) + altitude_km) * math.sin(lat_rad)
    return x, y, z


def calculate_link_geometry(
    station_lat_deg: float,
    station_lon_deg: float,
    satellite_lon_deg: float = BELINTERSAT_LON_DEG,
    satellite_alt_km: float = GEO_ALTITUDE_KM,
    station_alt_km: float = 0.0,
) -> SatelliteGeometry:
    """
    Slant range, elevation, azimuth and one-way delay from a station to a GEO satellite.

    Args:
        station_lat_deg: Geodetic latitude of the station, [-90, 90].
        station_lon_deg: Longitude of the station, [-180, 180].
        satellite_lon_deg: Longitude of the sub-satellite point, [-180, 180].
        satellite_alt_km: Satellite altitude above the equatorial radius (GEO: 35786 km).
        station_alt_km: Station height above the ellipsoid, >= 0.

    Returns:
        SatelliteGeometry. Values are not rounded. Elevation is negative when the
        satellite is below the local horizon.
    """
    validate_range(station_lat_deg, -90.0, 90.0, "station_lat_deg")
    validate_range(station_lon_deg, -180.0, 180.0, "station_lon_deg")
    validate_range(satellite_lon_deg, -180.0, 180.0, "satellite_lon_deg")
    validate_finite(satellite_alt_km=satellite_alt_km)
    validate_non_negative(station_alt_km=station_alt_km)

    lat = math.radians(station_lat_deg)
    lon = math.radians(station_lon_deg)
    sat_lon = math.radians(satellite_lon_deg)

    sx, sy, sz = _geodetic_to_ecef_km(lat, lon, station_alt_km)
    orbit_radius_km = WGS84_A_KM + satellite_alt_km
    dx = orbit_radius_km * math.cos(sat_lon) - sx
    dy = orbit_radius_km * math.sin(sat_lon) - sy
    dz = 0.0 - sz

    # Вектор станция → спутник в локальной системе East-North-Up
    east = -math.sin(lon) * dx + math.cos(lon) * dy
    north = (
        -math.sin(lat) * math.cos(lon) * dx
        - math.sin(lat) * math.sin(lon) * dy
        + math.cos(lat) * dz
    )
    up = (
        math.cos(lat) * math.cos(lon) * dx
        + math.cos(lat) * math.sin(lon) * dy
        + math.sin(lat) * dz
    )

    slant_range_km = math.sqrt(dx * dx + dy * dy + dz * dz)
    return SatelliteGeometry(
        slant_range_km=slant_range_km,
        elevation_deg=math.degrees(math.asin(up / slant_range_km)),
        azimuth_deg=math.degrees(math.atan2(east, north)) % 360.0,
        propagation_delay_ms=slant_range_km / LIGHT_SPEED_KM_S * 1000,
    )
