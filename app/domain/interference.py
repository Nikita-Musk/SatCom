import math
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.calculations.fspl import calculate_fspl
from app.calculations.geometry import calculate_link_geometry, calculate_satellite_separation
from app.calculations.interference import in_band_c_over_i_db, spectral_overlap_fraction
from app.domain.antenna_pattern import AntennaPattern
from app.domain.earth_station import EarthStation
from app.domain.propagation import LinkGeometry, PropagationConditions, PropagationModel
from app.domain.satellite import Satellite
from app.domain.units import Angle, Frequency
from app.domain.waveform import Waveform
from app.validation.validators import validate_finite, validate_range

if TYPE_CHECKING:  # только для аннотаций: link_budget импортирует этот модуль
    from app.domain.link_budget import LegResult


@dataclass(frozen=True)
class Contribution:
    """
    One term of the total noise, expressed as C/N (or C/I) in dB.

    cn_db is None when the term does not affect the carrier (no spectral overlap).
    """

    name: str
    cn_db: float | None
    overlap_fraction: float = 1.0
    note: str = ""


@dataclass(frozen=True)
class InterferenceContext:
    """Everything an interference source may need to know about the link being calculated."""

    station: EarthStation
    satellite: Satellite
    geometry: LinkGeometry
    waveform: Waveform
    conditions: PropagationConditions
    propagation_model: PropagationModel
    antenna_pattern: AntennaPattern
    uplink: "LegResult"
    downlink: "LegResult"


class InterferenceSource(ABC):
    """Strategy: something that adds noise-like interference to the carrier."""

    @abstractmethod
    def contributions(self, context: InterferenceContext) -> list[Contribution]: ...


def _band(
    carrier: Frequency, bandwidth: Frequency | None, center_offset_hz: float
) -> float:
    """Overlap fraction; an interferer without a given bandwidth is assumed identical to the carrier."""
    return spectral_overlap_fraction(
        carrier.hz, (bandwidth or carrier).hz, center_offset_hz
    )


@dataclass(frozen=True)
class FixedInterference(InterferenceSource):
    """
    An interferer whose total C/I is known (e.g. from coordination data), with its spectral extent.

    `c_over_i_db` compares the total carrier power with the total interferer power; only the part of
    the interferer inside the carrier's band counts. Without `bandwidth` the interferer is assumed to
    occupy exactly the carrier band.
    """

    name: str
    c_over_i_db: float
    bandwidth: Frequency | None = None
    center_offset_hz: float = 0.0

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Interference name must not be empty")
        validate_finite(c_over_i_db=self.c_over_i_db, center_offset_hz=self.center_offset_hz)

    def contributions(self, context: InterferenceContext) -> list[Contribution]:
        fraction = _band(context.waveform.bandwidth, self.bandwidth, self.center_offset_hz)
        return [
            Contribution(
                self.name,
                in_band_c_over_i_db(self.c_over_i_db, fraction),
                fraction,
                f"C/I {self.c_over_i_db:.1f} дБ, в полосе несущей {fraction * 100:.0f} % мощности помехи",
            )
        ]


@dataclass(frozen=True)
class AdjacentSatelliteInterference(InterferenceSource):
    """
    Downlink interference from a carrier of a neighbouring GSO satellite received through the
    sidelobes of the station antenna.

    C/I = (EIRP_wanted − L_wanted + G_boresight) − (EIRP_adjacent − L_adjacent + G(θ)),
    where θ is the angle between the two satellites seen from the station and G(θ) follows the
    antenna pattern (co-polar, or cross-polar if the neighbour uses the orthogonal polarization).
    Rain is assumed equal on both paths.
    """

    name: str
    longitude_deg: float
    eirp_dbw: float  # EIRP несущей соседнего спутника в сторону станции
    bandwidth: Frequency | None = None
    center_offset_hz: float = 0.0
    orthogonal_polarization: bool = False

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Adjacent satellite name must not be empty")
        validate_range(self.longitude_deg, -180.0, 180.0, "longitude_deg")
        validate_finite(eirp_dbw=self.eirp_dbw, center_offset_hz=self.center_offset_hz)

    def contributions(self, context: InterferenceContext) -> list[Contribution]:
        station, wanted = context.station, context.satellite
        location = station.location
        if abs(self.longitude_deg - wanted.longitude_deg) < 1e-9:
            raise ValueError(f"'{self.name}' is at the same longitude as the wanted satellite")

        neighbour = calculate_link_geometry(
            location.latitude_deg,
            location.longitude_deg,
            self.longitude_deg,
            wanted.altitude.km,
            location.altitude.km,
        )
        if neighbour.elevation_deg <= 0:
            raise ValueError(f"'{self.name}' ({self.longitude_deg}°) is below the horizon of the station")

        separation = calculate_satellite_separation(
            location.latitude_deg,
            location.longitude_deg,
            wanted.longitude_deg,
            self.longitude_deg,
            wanted.altitude.km,
            location.altitude.km,
        )
        antenna = station.receive.antenna
        frequency = context.downlink.frequency
        off_axis = Angle(separation.angle_deg)
        pattern = context.antenna_pattern
        g_main = antenna.gain_dbi(frequency)
        g_off = (
            pattern.cross_polar_gain_dbi(antenna, frequency, off_axis)
            if self.orthogonal_polarization
            else pattern.co_polar_gain_dbi(antenna, frequency, off_axis)
        )

        wanted_power = context.downlink.eirp_dbw - context.downlink.path_loss.fspl_db + g_main
        interferer_power = (
            self.eirp_dbw - calculate_fspl(frequency.ghz, neighbour.slant_range_km) + g_off
        )
        total_c_over_i = wanted_power - interferer_power

        fraction = _band(context.waveform.bandwidth, self.bandwidth, self.center_offset_hz)
        kind = "кросс-пол" if self.orthogonal_polarization else "ко-пол"
        return [
            Contribution(
                self.name,
                in_band_c_over_i_db(total_c_over_i, fraction),
                fraction,
                f"угол {separation.angle_deg:.2f}°, G({kind}) {g_off:.1f} дБи, "
                f"подавление {g_main - g_off:.1f} дБ, {context.antenna_pattern.name}",
            )
        ]


@dataclass(frozen=True)
class CrossPolarReuse(InterferenceSource):
    """
    Interference between the two polarizations of the wanted satellite when both carry the
    same frequencies (frequency reuse). The reuse carrier is assumed equal in level and bandwidth,
    so C/I equals the total cross-polar discrimination of each leg:
        1/XPD = 1/XPD_station + 1/XPD_satellite + 1/XPD_rain      (rain per ITU-R P.618)
    """

    station_xpd_db: float = 30.0
    satellite_xpd_db: float = 30.0

    def __post_init__(self) -> None:
        validate_finite(station_xpd_db=self.station_xpd_db, satellite_xpd_db=self.satellite_xpd_db)

    def contributions(self, context: InterferenceContext) -> list[Contribution]:
        result: list[Contribution] = []
        for label, leg in (("Uplink", context.uplink), ("Downlink", context.downlink)):
            rain_xpd = context.propagation_model.rain_cross_polar_discrimination_db(
                leg.frequency, context.geometry, context.conditions, leg.path_loss.rain_db
            )
            inverse = sum(
                10 ** (-xpd / 10) for xpd in (self.station_xpd_db, self.satellite_xpd_db, rain_xpd)
            )
            total = -10 * math.log10(inverse)
            rain_text = "нет дождя" if math.isinf(rain_xpd) else f"дождь {rain_xpd:.1f} дБ"
            result.append(
                Contribution(
                    f"Кросс-поляризация ({label})",
                    total,
                    1.0,
                    f"станция {self.station_xpd_db:.0f} дБ, спутник {self.satellite_xpd_db:.0f} дБ, {rain_text}",
                )
            )
        return result

