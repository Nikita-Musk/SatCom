"""
Sub-satellite longitude of a geostationary satellite from its orbital elements (two-line element
set fields as published by CelesTrak).

The elements are mean elements; for a near-circular, near-equatorial orbit the error of this simple
two-body conversion is a few hundredths of a degree, far below the accuracy that matters for
adjacent-satellite spacing (the pointing and the antenna patterns work in whole tenths of a degree).
"""
import math
from datetime import datetime

SIDEREAL_DAY_REVOLUTIONS = 1.00273790935  # оборотов в сутки при неподвижном положении относительно Земли
_UNIX_EPOCH_JD = 2440587.5


def julian_date(moment: datetime) -> float:
    """Julian date of a naive UTC datetime."""
    return (moment - datetime(1970, 1, 1)).total_seconds() / 86400.0 + _UNIX_EPOCH_JD


def greenwich_sidereal_angle_deg(moment: datetime) -> float:
    """Greenwich mean sidereal time in degrees (IAU 1982), for a naive UTC datetime."""
    jd = julian_date(moment)
    t = (jd - 2451545.0) / 36525.0
    angle = 280.46061837 + 360.98564736629 * (jd - 2451545.0) + 0.000387933 * t * t - t**3 / 38710000.0
    return angle % 360.0


def true_anomaly_rad(mean_anomaly_deg: float, eccentricity: float) -> float:
    """True anomaly by Newton iteration on Kepler's equation."""
    mean = math.radians(mean_anomaly_deg)
    ecc_anomaly = mean if eccentricity < 0.8 else math.pi
    for _ in range(50):
        step = (ecc_anomaly - eccentricity * math.sin(ecc_anomaly) - mean) / (1 - eccentricity * math.cos(ecc_anomaly))
        ecc_anomaly -= step
        if abs(step) < 1e-13:
            break
    return 2 * math.atan2(
        math.sqrt(1 + eccentricity) * math.sin(ecc_anomaly / 2),
        math.sqrt(1 - eccentricity) * math.cos(ecc_anomaly / 2),
    )


def geostationary_longitude_deg(
    epoch: datetime,
    raan_deg: float,
    argument_of_perigee_deg: float,
    mean_anomaly_deg: float,
    inclination_deg: float,
    eccentricity: float,
) -> float:
    """Longitude (east positive, -180…180) under the satellite at `epoch`."""
    argument_of_latitude = math.radians(argument_of_perigee_deg) + true_anomaly_rad(mean_anomaly_deg, eccentricity)
    raan, inc = math.radians(raan_deg), math.radians(inclination_deg)
    x = math.cos(raan) * math.cos(argument_of_latitude) - math.sin(raan) * math.sin(argument_of_latitude) * math.cos(inc)
    y = math.sin(raan) * math.cos(argument_of_latitude) + math.cos(raan) * math.sin(argument_of_latitude) * math.cos(inc)
    right_ascension = math.degrees(math.atan2(y, x))
    return (right_ascension - greenwich_sidereal_angle_deg(epoch) + 180.0) % 360.0 - 180.0


def drift_deg_per_day(mean_motion_rev_per_day: float) -> float:
    """East-west drift of the sub-satellite point relative to the Earth (positive = eastward)."""
    return (mean_motion_rev_per_day - SIDEREAL_DAY_REVOLUTIONS) * 360.0
