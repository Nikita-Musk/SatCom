"""
Typical losses of an earth station that depend on the band, the direction and the antenna size.

There is no standard table of "coupling loss" or "mispointing loss" by antenna diameter: both are
properties of the particular feed chain and installation. What follows is the physics that can be
stated and the published figures that exist; everything is a typical value for use when the user has
not entered his own (the report lists it as an automatic choice), and a vendor datasheet always wins.

Coupling loss (feed → LNA on receive, HPA/BUC → feed on transmit) is the sum of the insertion losses
of the OMT, the diplexer and the waveguide between them. Typical datasheet values:
  * Ku-band integrated OMT with transmit-reject filter: feed → LNB port ≤ 0.4 dB, transmitter → feed ≤ 0.2 dB
    (Norsat OMT-KUE datasheet);
  * Ku-band diplexer: 0.2 dB (transmit), 0.3 dB (receive) (commercial C/Ku diplexer datasheet);
  * combined C/Ku OMT: 0.5 dB typical in C-band (3.7–4.2 GHz), 0.7 dB typical in Ku-band (10.95–12.75 GHz)
    (ISRO/NSIL OMT datasheet);
  * Ka-band OMT, 22–33 GHz: 0.65 dB typical (Mi-Wave WR-34 datasheet).
A long waveguide run between a remote HPA and the feed adds more (about 0.1 dB per metre in Ku-band
rigid waveguide); the length is not known here, so it is not included: enter the coupling loss yourself.

Mispointing loss of a Gaussian beam:  L = 12·(θe / θ3dB)² dB with θ3dB ≈ 70·λ/D degrees, accurate for
errors up to about half the beamwidth. The error θe is what a given installation achieves; it is not
the same at all sizes. An antenna is peaked on the received signal to a fraction of its beamwidth,
so a typical figure is 20 % of θ3dB (12·0.2² = 0.48 dB, and the common link-budget allowance of
0.5 dB), but for the small antennas with a wide beam the absolute error is limited by what the operator
permits: Eutelsat EESS 502 (Issue 16 Rev. 5, 2022, §4.4.2) requires the beam axis of non-tracking
terminals to stay within ±0.4° of the satellite.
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

# Типовая потеря связи с облучателем, дБ: (передача, приём), и источник
COUPLING_LOSS_DB: dict[str, tuple[float, float]] = {
    "C": (0.3, 0.5),
    "X": (0.3, 0.5),
    "Ku": (0.2, 0.4),
    "Ka": (0.65, 0.65),
}
COUPLING_LOSS_FALLBACK_DB = 0.3

# Шум антенны, не относящийся к небу (перелив облучателя за край зеркала, земля, боковые лепестки), К.
# По паспортам антенн (antenna_reference.py): C 35–39 К (среднее 37.5 → 38), Ku медиана 21 К (разброс 7–41, производители сильно расходятся)
SPILLOVER_NOISE_K = {"C": 38.0, "Ku": 21.0}


def band_of(frequency_ghz: float) -> str | None:
    """C, X, Ku or Ka for a frequency in GHz; None outside the commercial satellite bands."""
    for low, high, name in _BANDS:
        if low <= frequency_ghz <= high:
            return name
    return None


def typical_coupling_loss_db(frequency_ghz: float, direction: Direction) -> float:
    """Typical coupling loss of the feed chain for the band and the direction (see the module note)."""
    losses = COUPLING_LOSS_DB.get(band_of(frequency_ghz) or "")
    if losses is None:
        return COUPLING_LOSS_FALLBACK_DB
    return losses[0] if direction == "transmit" else losses[1]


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


def typical_spillover_noise_k(frequency_ghz: float) -> float:
    """Antenna noise from spillover and ground for the band (30 K outside C and Ku)."""
    from app.calculations.constants import SPILLOVER_NOISE_K as DEFAULT

    return SPILLOVER_NOISE_K.get(band_of(frequency_ghz) or "", DEFAULT)


# Малошумящий конвертер (LNB) по паспортам: C-диапазон 20 К типовой, 25 К максимальный; Ku-диапазон 0.7 дБ типовой,
# 0.8 дБ максимальный (Norsat 3000C / 8000R, HS1000A / 1000-series; у разных ревизий и моделей значения разные).
# Для расчёта берётся гарантируемое (максимальное) значение паспорта.
LNB_C_BAND_TEMPERATURE_K = 25.0
LNB_KU_BAND_NOISE_FIGURE_DB = 0.8
LNB_FALLBACK_NOISE_FIGURE_DB = 1.0  # другие диапазоны: типовых паспортных данных здесь нет


def typical_lnb(frequency_ghz: float) -> tuple[str, float]:
    """Typical LNB for the receive band: ("temperature", K) for C-band, ("noise_figure", dB) otherwise."""
    band = band_of(frequency_ghz)
    if band == "C":
        return "temperature", LNB_C_BAND_TEMPERATURE_K
    if band == "Ku":
        return "noise_figure", LNB_KU_BAND_NOISE_FIGURE_DB
    return "noise_figure", LNB_FALLBACK_NOISE_FIGURE_DB
