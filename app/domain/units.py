"""
Value objects for physical quantities.

Each quantity has one canonical internal unit and named constructors, so a
frequency in GHz can never be confused with one in Hz, or a power in watts with
one in dBW. Logarithmic quantities that are only ever used as results (dB, dBi,
dB/K) stay plain floats and carry their unit in the attribute name.
"""
import math
from dataclasses import dataclass

from app.validation.validators import validate_finite, validate_non_negative, validate_positive_finite


@dataclass(frozen=True, order=True)
class Frequency:
    """Frequency, stored in hertz. Must be > 0."""

    hz: float

    def __post_init__(self) -> None:
        validate_positive_finite(hz=self.hz)

    @classmethod
    def from_ghz(cls, ghz: float) -> "Frequency":
        return cls(ghz * 1e9)

    @classmethod
    def from_mhz(cls, mhz: float) -> "Frequency":
        return cls(mhz * 1e6)

    @property
    def ghz(self) -> float:
        return self.hz / 1e9

    @property
    def mhz(self) -> float:
        return self.hz / 1e6


@dataclass(frozen=True, order=True)
class Power:
    """Power, stored in watts. Must be > 0 (so that dBW is defined)."""

    watts: float

    def __post_init__(self) -> None:
        validate_positive_finite(watts=self.watts)

    @classmethod
    def from_dbw(cls, dbw: float) -> "Power":
        validate_finite(dbw=dbw)
        return cls(10 ** (dbw / 10))

    @property
    def dbw(self) -> float:
        return 10 * math.log10(self.watts)


@dataclass(frozen=True, order=True)
class Distance:
    """Distance or length, stored in metres. Must be >= 0."""

    meters: float

    def __post_init__(self) -> None:
        validate_non_negative(meters=self.meters)

    @classmethod
    def from_km(cls, km: float) -> "Distance":
        return cls(km * 1000.0)

    @property
    def km(self) -> float:
        return self.meters / 1000.0


@dataclass(frozen=True, order=True)
class Angle:
    """Angle, stored in degrees (may be negative, e.g. elevation below the horizon)."""

    degrees: float

    def __post_init__(self) -> None:
        validate_finite(degrees=self.degrees)

    @property
    def radians(self) -> float:
        return math.radians(self.degrees)


@dataclass(frozen=True, order=True)
class Temperature:
    """Noise temperature, stored in kelvin. Must be >= 0."""

    kelvin: float

    def __post_init__(self) -> None:
        validate_non_negative(kelvin=self.kelvin)
