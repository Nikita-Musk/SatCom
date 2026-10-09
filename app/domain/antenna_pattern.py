from typing import Protocol

from app.calculations.antenna_patterns import (
    s465_gain_dbi,
    s580_gain_dbi,
    s731_cross_polar_gain_dbi,
)
from app.domain.antenna import Antenna
from app.domain.units import Angle, Frequency


class AntennaPattern(Protocol):
    """Strategy: how an antenna's gain falls off with the angle from its boresight."""

    name: str

    def co_polar_gain_dbi(self, antenna: Antenna, frequency: Frequency, off_axis: Angle) -> float: ...

    def cross_polar_gain_dbi(self, antenna: Antenna, frequency: Frequency, off_axis: Angle) -> float: ...


class ItuS580Pattern:
    """ITU-R S.580-6 design objective (S.465-6 beyond 26.3° and for D/λ < 50); cross-polar per S.731-1."""

    name = "ITU-R S.580-6"

    def co_polar_gain_dbi(self, antenna: Antenna, frequency: Frequency, off_axis: Angle) -> float:
        return s580_gain_dbi(off_axis.degrees, antenna.d_over_lambda(frequency), antenna.gain_dbi(frequency))

    def cross_polar_gain_dbi(self, antenna: Antenna, frequency: Frequency, off_axis: Angle) -> float:
        return s731_cross_polar_gain_dbi(
            off_axis.degrees, antenna.d_over_lambda(frequency), antenna.gain_dbi(frequency)
        )


class ItuS465Pattern(ItuS580Pattern):
    """ITU-R S.465-6 coordination envelope (3 dB looser than S.580 in the near sidelobes); cross-polar per S.731-1."""

    name = "ITU-R S.465-6"

    def co_polar_gain_dbi(self, antenna: Antenna, frequency: Frequency, off_axis: Angle) -> float:
        return s465_gain_dbi(off_axis.degrees, antenna.d_over_lambda(frequency), antenna.gain_dbi(frequency))
