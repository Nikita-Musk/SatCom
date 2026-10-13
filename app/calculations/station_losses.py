"""
Physics of the earth-station antenna losses and the fallback typical values (the methodology's tables, which are
used first, are in station_typical.py).

Mispointing loss of a Gaussian beam:  L = 12·(θe / θ3dB)² dB with θ3dB ≈ 70·λ/D degrees, accurate for errors up
to about half the beamwidth. The error θe is what a given installation achieves; for the bands without a table
(X, Ka) it is taken as 20 % of θ3dB (12·0.2² = 0.48 dB, the common link-budget allowance of 0.5 dB), but at most
0.4°: Eutelsat EESS 502 (Issue 16 Rev. 5, 2022, §4.4.2) requires the beam axis of non-tracking terminals to stay
within ±0.4° of the satellite.

Spillover noise: antenna noise not coming from the sky (spillover, ground, sidelobes), derived from published antenna
datasheets (antenna_reference.py).
"""
import math
from typing import Literal

from app.calculations.constants import LIGHT_SPEED

Direction = Literal["transmit", "receive"]

# Доля ширины луча, до которой антенну удаётся навести по принимаемому сигналу
PEAKING_FRACTION_OF_BEAMWIDTH = 0.2
# Предельная погрешность наведения антенны без слежения, градусы (Eutelsat EESS 502 Issue 16 Rev. 5, §4.4.2)
MAX_POINTING_ERROR_DEG = 0.4

# (нижняя граница ГГц, верхняя граница ГГц, диапазон)
_BANDS = (
    (3.4, 7.1, "C"),
    (7.1, 8.5, "X"),
    (10.7, 14.8, "Ku"),
    (17.3, 31.0, "Ka"),
)

# Шум антенны, не относящийся к небу (перелив облучателя за край зеркала, земля, боковые лепестки), К.
# По паспортам антенн (antenna_reference.py): C 35–39 К (среднее 37.5 → 38), Ku медиана 21 К (разброс 7–41, производители сильно расходятся)
SPILLOVER_NOISE_K = {"C": 38.0, "Ku": 21.0}


BAND_RANGES_GHZ: dict[str, tuple[float, float]] = {name: (low, high) for low, high, name in _BANDS}


def band_of(frequency_ghz: float) -> str | None:
    """C, X, Ku or Ka for a frequency in GHz; None outside the commercial satellite bands."""
    for low, high, name in _BANDS:
        if low <= frequency_ghz <= high:
            return name
    return None


def resolve_band(frequency_ghz: float, band: str | None) -> str | None:
    """The band the user chose; without a choice the one the frequency belongs to."""
    return band if band is not None else band_of(frequency_ghz)


def beamwidth_3db_deg(diameter_m: float, frequency_ghz: float) -> float:
    """Half-power beamwidth of a reflector: 70·λ/D degrees."""
    if diameter_m <= 0 or frequency_ghz <= 0:
        raise ValueError("diameter_m and frequency_ghz must be positive")
    return 70.0 * (LIGHT_SPEED / (frequency_ghz * 1e9)) / diameter_m


def typical_pointing_error_deg(diameter_m: float, frequency_ghz: float) -> float:
    """Pointing error of an antenna peaked on the signal: 20 % of the beamwidth, at most 0.4°."""
    return min(PEAKING_FRACTION_OF_BEAMWIDTH * beamwidth_3db_deg(diameter_m, frequency_ghz), MAX_POINTING_ERROR_DEG)


def mispointing_loss_db(diameter_m: float, frequency_ghz: float, pointing_error_deg: float) -> float:
    """Gain lost to a pointing error: 12·(θe/θ3dB)²; the Gaussian model holds up to half a beamwidth."""
    if pointing_error_deg < 0 or not math.isfinite(pointing_error_deg):
        raise ValueError(f"pointing_error_deg must be a non-negative number, got {pointing_error_deg}")
    return 12.0 * (pointing_error_deg / beamwidth_3db_deg(diameter_m, frequency_ghz)) ** 2


def typical_mispointing_loss_db(diameter_m: float, frequency_ghz: float) -> float:
    return mispointing_loss_db(diameter_m, frequency_ghz, typical_pointing_error_deg(diameter_m, frequency_ghz))


def typical_spillover_noise_k(frequency_ghz: float, band: str | None = None) -> float:
    """Antenna noise from spillover and ground for the band (30 K outside C and Ku)."""
    from app.calculations.constants import SPILLOVER_NOISE_K as DEFAULT

    return SPILLOVER_NOISE_K.get(resolve_band(frequency_ghz, band) or "", DEFAULT)

