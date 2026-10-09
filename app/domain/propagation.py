from dataclasses import dataclass
from typing import Protocol

from app.calculations.constants import LIGHT_SPEED_KM_S, MIN_ELEVATION_DEG
from app.calculations.fspl import calculate_fspl
from app.calculations.geometry import calculate_link_geometry
from app.calculations.propagation import calculate_atmospheric_loss, calculate_rain_loss
from app.domain.earth_station import GroundLocation
from app.domain.satellite import Satellite
from app.domain.units import Angle, Distance, Frequency


@dataclass(frozen=True)
class LinkGeometry:
    """Pointing geometry between a ground station and a satellite."""

    elevation: Angle
    slant_range: Distance

    @classmethod
    def between(cls, location: GroundLocation, satellite: Satellite) -> "LinkGeometry":
        """Compute geometry for a satellite on the equatorial (GEO) arc."""
        geo = calculate_link_geometry(
            station_lat_deg=location.latitude_deg,
            station_lon_deg=location.longitude_deg,
            satellite_lon_deg=satellite.longitude_deg,
            satellite_alt_km=satellite.altitude.km,
        )
        return cls(Angle(geo.elevation_deg), Distance.from_km(geo.slant_range_km))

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
    climate_zone: str


@dataclass(frozen=True)
class PathLoss:
    """Loss along the slant path, in dB."""

    fspl_db: float
    atmospheric_db: float
    rain_db: float

    @property
    def total_db(self) -> float:
        return self.fspl_db + self.atmospheric_db + self.rain_db


class PropagationModel(Protocol):
    """Strategy: any model that can turn geometry and conditions into path loss."""

    def path_loss(
        self,
        frequency: Frequency,
        geometry: LinkGeometry,
        site: GroundLocation,
        conditions: PropagationConditions,
    ) -> PathLoss: ...


class SimplifiedItuModel:
    """Free-space loss + simplified ITU-R P.676 gases + simplified ITU-R P.618 rain."""

    def path_loss(
        self,
        frequency: Frequency,
        geometry: LinkGeometry,
        site: GroundLocation,
        conditions: PropagationConditions,
    ) -> PathLoss:
        return PathLoss(
            fspl_db=calculate_fspl(frequency.ghz, geometry.slant_range.km),
            atmospheric_db=calculate_atmospheric_loss(frequency.ghz, geometry.elevation.degrees),
            rain_db=calculate_rain_loss(
                frequency_ghz=frequency.ghz,
                elevation_deg=geometry.elevation.degrees,
                climate_zone=conditions.climate_zone,
                altitude_m=site.altitude.meters,
                availability_pct=conditions.availability_pct,
            ),
        )
