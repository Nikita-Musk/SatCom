import math
import threading
from dataclasses import dataclass
from typing import Any, Protocol

import itur
from itur.models import itu837

from app.calculations.constants import LIGHT_SPEED_KM_S, MIN_ELEVATION_DEG
from app.calculations.fspl import calculate_fspl
from app.calculations.geometry import calculate_link_geometry
from app.domain.antenna import Antenna
from app.domain.earth_station import GroundLocation
from app.domain.satellite import Satellite
from app.domain.units import Angle, Distance, Frequency
from app.validation.validators import validate_range


@dataclass(frozen=True)
class LinkGeometry:
    """Pointing geometry between a ground station and a satellite."""

    elevation: Angle
    slant_range: Distance
    azimuth: Angle | None = None  # неизвестен, если геометрия введена вручную

    @classmethod
    def between(cls, location: GroundLocation, satellite: Satellite) -> "LinkGeometry":
        """Compute geometry on the WGS84 ellipsoid for a satellite on the equatorial (GEO) arc."""
        geo = calculate_link_geometry(
            station_lat_deg=location.latitude_deg,
            station_lon_deg=location.longitude_deg,
            satellite_lon_deg=satellite.longitude_deg,
            satellite_alt_km=satellite.altitude.km,
            station_alt_km=location.altitude.km,
        )
        return cls(
            Angle(geo.elevation_deg), Distance.from_km(geo.slant_range_km), Angle(geo.azimuth_deg)
        )

    @property
    def propagation_delay_ms(self) -> float:
        """One-way propagation delay."""
        return self.slant_range.km / LIGHT_SPEED_KM_S * 1000

    def ensure_usable(self) -> None:
        """Raise ValueError if the satellite is not visible or too low for the models."""
        elevation = self.elevation.degrees
        if elevation <= 0:
            raise ValueError(
                f"Satellite is below the horizon for this location "
                f"(elevation = {elevation:.2f}°). "
                f"Check ground station coordinates and satellite position."
            )
        if elevation < MIN_ELEVATION_DEG:
            raise ValueError(
                f"Elevation {elevation:.2f}° is below the minimum "
                f"{MIN_ELEVATION_DEG}° supported by the propagation models."
            )


@dataclass(frozen=True)
class PropagationConditions:
    """Statistical conditions the link must survive."""

    availability_pct: float
    polarization_tilt_deg: float = 45.0  # 0 — горизонтальная, 90 — вертикальная, 45 — круговая


@dataclass(frozen=True)
class PathLoss:
    """Loss along the slant path, in dB."""

    fspl_db: float
    gaseous_db: float
    rain_db: float
    atmospheric_total_db: float  # суммарное затухание в атмосфере (не обязательно сумма слагаемых)
    cloud_db: float = 0.0
    scintillation_db: float = 0.0

    @property
    def total_db(self) -> float:
        return self.fspl_db + self.atmospheric_total_db


class PropagationModel(Protocol):
    """Strategy: any model that can turn geometry and conditions into path loss."""

    def path_loss(
        self,
        frequency: Frequency,
        geometry: LinkGeometry,
        site: GroundLocation,
        conditions: PropagationConditions,
        antenna: Antenna,
    ) -> PathLoss: ...

    def rain_cross_polar_discrimination_db(
        self,
        frequency: Frequency,
        geometry: LinkGeometry,
        conditions: PropagationConditions,
        rain_attenuation_db: float,
    ) -> float:
        """XPD caused by rain at the given co-polar rain attenuation (inf if there is no rain)."""
        ...


# itur хранит версию рекомендации в глобальном состоянии модуля — переключаем её только под замком
_ITUR_LOCK = threading.RLock()


class ItuPropagationModel:
    """
    Slant-path propagation per ITU-R, computed by the `itur` library:
    gases (P.676), rain (P.618 with P.837/P.838/P.839), clouds (P.840), scintillation (P.618),
    combined as in P.618 §2.5:  A_T = A_G + sqrt((A_R + A_C)² + A_S²).

    All weather statistics (rain rate P.837, water vapour P.836, temperature P.1510, pressure P.835,
    cloud liquid water P.840, rain height P.839) come from the ITU-R maps for the station
    coordinates. Valid for availability 95 … 99.999 % and elevation ≥ 5°.
    """

    MIN_AVAILABILITY_PCT = 95.0
    MAX_AVAILABILITY_PCT = 99.999

    def __init__(self, rainfall_map_version: int = 7) -> None:
        """
        Args:
            rainfall_map_version: Version of ITU-R P.837 used for the rain rate R0.01 of the site.
                7 is the current recommendation; 6 reproduces SatMaster Pro.
        """
        if rainfall_map_version not in (6, 7):
            raise ValueError("rainfall_map_version must be 6 or 7")
        self.rainfall_map_version = rainfall_map_version

    def _rain_rate_001(self, site: GroundLocation) -> float | None:
        """R0.01 from the selected P.837 map; None lets itur use its default (the current version)."""
        if self.rainfall_map_version == 7:
            return None
        with _ITUR_LOCK:
            previous = itu837.get_version()
            itu837.change_version(self.rainfall_map_version)
            try:
                return float(itu837.rainfall_rate(site.latitude_deg, site.longitude_deg, 0.01).value)
            finally:
                itu837.change_version(previous)

    def clear_sky_loss(
        self,
        frequency: Frequency,
        geometry: LinkGeometry,
        site: GroundLocation,
        conditions: PropagationConditions,
        antenna: Antenna,
    ) -> PathLoss:
        """Free-space loss and gaseous absorption at the median water vapour (no rain, clouds, scintillation)."""
        gaseous = _db(
            itur.atmospheric_attenuation_slant_path(
                site.latitude_deg,
                site.longitude_deg,
                frequency.ghz,
                geometry.elevation.degrees,
                50.0,
                antenna.diameter.meters,
                hs=site.altitude.km,
                eta=antenna.efficiency,
                include_rain=False,
                include_clouds=False,
                include_scintillation=False,
            )
        )
        return PathLoss(
            fspl_db=calculate_fspl(frequency.ghz, geometry.slant_range.km),
            gaseous_db=gaseous,
            rain_db=0.0,
            atmospheric_total_db=gaseous,
        )

    def topographic_altitude_m(self, latitude_deg: float, longitude_deg: float) -> float:
        """Height of the ground above sea level from the ITU-R P.1511 map (never below zero)."""
        return max(0.0, _db(itur.topographic_altitude(latitude_deg, longitude_deg)) * 1000.0)

    def surface_temperature_k(self, site: GroundLocation) -> float:
        """Annual mean surface temperature (ITU-R P.1510), used as the mean radiating temperature of rain."""
        return _db(itur.surface_mean_temperature(site.latitude_deg, site.longitude_deg))

    def path_loss(
        self,
        frequency: Frequency,
        geometry: LinkGeometry,
        site: GroundLocation,
        conditions: PropagationConditions,
        antenna: Antenna,
    ) -> PathLoss:
        validate_range(
            conditions.availability_pct,
            self.MIN_AVAILABILITY_PCT,
            self.MAX_AVAILABILITY_PCT,
            "availability_pct",
        )
        validate_range(conditions.polarization_tilt_deg, 0.0, 90.0, "polarization_tilt_deg")

        exceedance_pct = 100.0 - conditions.availability_pct
        gaseous, cloud, rain, scintillation, total = itur.atmospheric_attenuation_slant_path(
            site.latitude_deg,
            site.longitude_deg,
            frequency.ghz,
            geometry.elevation.degrees,
            exceedance_pct,
            antenna.diameter.meters,
            hs=site.altitude.km,
            R001=self._rain_rate_001(site),
            eta=antenna.efficiency,
            tau=conditions.polarization_tilt_deg,
            return_contributions=True,
        )
        return PathLoss(
            fspl_db=calculate_fspl(frequency.ghz, geometry.slant_range.km),
            gaseous_db=_db(gaseous),
            rain_db=_db(rain),
            cloud_db=_db(cloud),
            scintillation_db=_db(scintillation),
            atmospheric_total_db=_db(total),
        )


    def rain_cross_polar_discrimination_db(
        self,
        frequency: Frequency,
        geometry: LinkGeometry,
        conditions: PropagationConditions,
        rain_attenuation_db: float,
    ) -> float:
        """
        ITU-R P.618 rain depolarization. The method is valid for 4–55 GHz and elevations up to 60°: outside
        them the value at the nearest limit is used (below 4 GHz — C-band downlinks — that is conservative,
        as depolarization falls with frequency).
        """
        if rain_attenuation_db <= 0:
            return math.inf
        xpd = itur.models.itu618.rain_cross_polarization_discrimination(
            rain_attenuation_db,
            min(max(frequency.ghz, 4.0), 55.0),
            min(geometry.elevation.degrees, 60.0),
            100.0 - conditions.availability_pct,
            conditions.polarization_tilt_deg,
        )
        return _db(xpd)


def _db(quantity: Any) -> float:
    """Convert an itur result (pint Quantity in dB) to a plain float."""
    value = getattr(quantity, "value", quantity)
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Propagation model returned a non-finite attenuation")
    return result
