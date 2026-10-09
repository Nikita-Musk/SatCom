from dataclasses import dataclass

from app.calculations.eirp import calculate_eirp
from app.calculations.gt import calculate_g_over_t
from app.calculations.noise import (
    calculate_antenna_noise_under_attenuation,
    calculate_receiver_noise_temperature,
    calculate_system_noise_temperature,
)
from app.domain.antenna import Antenna
from app.domain.units import Distance, Frequency, Power, Temperature
from app.validation.validators import validate_non_negative, validate_range


@dataclass(frozen=True)
class GroundLocation:
    """Position of a ground station."""

    latitude_deg: float
    longitude_deg: float
    altitude: Distance = Distance(0.0)

    def __post_init__(self) -> None:
        validate_range(self.latitude_deg, -90.0, 90.0, "latitude_deg")
        validate_range(self.longitude_deg, -180.0, 180.0, "longitude_deg")


@dataclass(frozen=True)
class TransmitChain:
    """Transmit side of an earth station: amplifier output → feed → antenna."""

    power: Power
    feed_loss_db: float
    antenna: Antenna

    def __post_init__(self) -> None:
        validate_non_negative(feed_loss_db=self.feed_loss_db)

    def eirp_dbw(self, frequency: Frequency) -> float:
        return calculate_eirp(
            tx_power_dbw=self.power.dbw,
            antenna_gain_dbi=self.antenna.gain_dbi(frequency),
            losses_db=self.feed_loss_db,
        )


@dataclass(frozen=True)
class ReceiveChain:
    """Receive side of an earth station: antenna → feed → LNB."""

    antenna: Antenna
    noise_figure_db: float
    line_loss_db: float
    antenna_noise_temperature: Temperature

    def __post_init__(self) -> None:
        validate_non_negative(noise_figure_db=self.noise_figure_db, line_loss_db=self.line_loss_db)

    @property
    def receiver_noise_temperature(self) -> Temperature:
        return Temperature(calculate_receiver_noise_temperature(self.noise_figure_db))

    def antenna_noise_temperature_at(self, sky_attenuation_db: float = 0.0) -> Temperature:
        """Antenna noise temperature, raised by rain/cloud attenuation of the path."""
        return Temperature(
            calculate_antenna_noise_under_attenuation(
                self.antenna_noise_temperature.kelvin, sky_attenuation_db
            )
        )

    def system_noise_temperature_at(self, sky_attenuation_db: float = 0.0) -> Temperature:
        return Temperature(
            calculate_system_noise_temperature(
                self.antenna_noise_temperature_at(sky_attenuation_db).kelvin,
                self.receiver_noise_temperature.kelvin,
                self.line_loss_db,
            )
        )

    @property
    def system_noise_temperature(self) -> Temperature:
        """System noise temperature in clear sky."""
        return self.system_noise_temperature_at(0.0)

    def g_over_t_db_k(self, frequency: Frequency, sky_attenuation_db: float = 0.0) -> float:
        """G/T; with sky_attenuation_db > 0 the sky noise of the rain/clouds is included."""
        return calculate_g_over_t(
            antenna_gain_dbi=self.antenna.gain_dbi(frequency),
            system_noise_temp_k=self.system_noise_temperature_at(sky_attenuation_db).kelvin,
        )


@dataclass(frozen=True)
class EarthStation:
    location: GroundLocation
    transmit: TransmitChain
    receive: ReceiveChain
