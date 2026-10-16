"""
Typical values of an earth station and its link, taken from the user's methodology (an old training manual:
the figures are given as typical, their correctness for today's equipment is not guaranteed) and used when the
user has not entered his own. Everything chosen from here is listed in the report as an automatic choice.

  * Station type. Coupling loss (feed, OMT, waveguide between the HPA/LNA and the antenna): VSAT 0.3 dB, HUB 1 dB,
    DEFAULT 0.5 dB (the value of the user's SatMaster runs).
  * Antenna gain. The methodology gives the gain of antennas of 0.6–11.3 m as  G = G0 + 20·lg(f / f0)  with
    f0 = 6.0 / 3.8 GHz (C-band transmit / receive) and 14.25 / 12.50 GHz (Ku-band transmit / receive). Such a
    gain is that of a constant aperture efficiency:  C-band 0.65 (transmit) and 0.70 (receive), Ku-band 0.60 and
    0.65 (0.56 and 0.57 for 0.6 m). Published antenna datasheets give 0.63–0.69 (calculations/antenna_reference.py).
  * Antenna mispointing loss by diameter, band and direction (table below). It grows with the diameter and as the
    square of the frequency, which is what a fixed angular error does: it corresponds to an error of about 0.23°/√D
    (D in metres) of the beam axis. Antennas of 6 m and larger are taken with a tracking system (GS 7200, step-track):
    0.12 dB.
  * Interference densities at saturation, dB·Hz: adjacent channel 142 (uplink); cross-polar / co-channel 106 in
    Ku-band and 96 in C-band; HPA intermodulation 140. The manual states them for the uplink; the downlink takes the
    same values, as in the user's SatMaster reports.
  * Adjacent-satellite interference Csat/ASIo 100 dB·Hz on both legs when no neighbour is listed and no density is
    typed: it is the value of every SatMaster report of the user (printed as "100.00", the format of a program
    default, unlike the figures he types), and it costs a narrow carrier 2 dB or more of power (its C/ASI falls with
    the carrier's input back-off). Neighbours that are listed are calculated from the antenna patterns instead.
  * LNB noise figure when the equipment is unknown: 0.5 dB in C-band and 1.0 dB in Ku-band (typical 0.3–0.4 and 0.8–0.9
    dB plus a small margin).
  * HPA output back-off (underuse of the station amplifier): 0 dB for one carrier per HPA, 1 dB for several; for
    16APSK and higher it is larger — the increase is taken from the measured single-carrier back-off of a TWTA
    (16APSK 1.6 dB, 32APSK 3.2 dB, see single_carrier.py), the manual gives no numbers.
"""
import math
from typing import Literal

from app.calculations.constants import LIGHT_SPEED
from app.calculations.single_carrier import single_carrier_twta_raw_obo_db
from app.calculations.station_losses import resolve_band

StationType = Literal["VSAT", "HUB", "DEFAULT"]
STATION_TYPES: tuple[StationType, ...] = ("VSAT", "HUB", "DEFAULT")
Direction = Literal["transmit", "receive"]


def direction_of(leg: str) -> Direction:
    """The uplink station transmits, the downlink station receives."""
    return "transmit" if leg == "uplink" else "receive"

COUPLING_LOSS_DB: dict[str, float] = {"VSAT": 0.3, "HUB": 1.0, "DEFAULT": 0.5}

# --- antenna gain: G0 (dBi) at f0 for C Tx, C Rx, Ku Tx, Ku Rx -------------------------------------------------
GAIN_REFERENCE_GHZ = {("C", "transmit"): 6.0, ("C", "receive"): 3.8, ("Ku", "transmit"): 14.25, ("Ku", "receive"): 12.50}
_GAIN_TABLE: dict[float, dict[tuple[str, str], float]] = {
    0.6: {("Ku", "transmit"): 36.50, ("Ku", "receive"): 35.50},
    0.9: {("Ku", "transmit"): 40.34, ("Ku", "receive"): 39.55},
    1.2: {("C", "transmit"): 35.68, ("C", "receive"): 32.03, ("Ku", "transmit"): 42.84, ("Ku", "receive"): 42.05},
    1.8: {("C", "transmit"): 39.20, ("C", "receive"): 35.55, ("Ku", "transmit"): 46.36, ("Ku", "receive"): 45.57},
    2.4: {("C", "transmit"): 41.70, ("C", "receive"): 38.05, ("Ku", "transmit"): 48.86, ("Ku", "receive"): 48.07},
    3.0: {("C", "transmit"): 43.64, ("C", "receive"): 39.99, ("Ku", "transmit"): 50.80, ("Ku", "receive"): 50.01},
    3.7: {("C", "transmit"): 45.46, ("C", "receive"): 41.81, ("Ku", "transmit"): 52.62, ("Ku", "receive"): 51.83},
    4.5: {("C", "transmit"): 47.16, ("C", "receive"): 43.51, ("Ku", "transmit"): 54.32, ("Ku", "receive"): 53.53},
    5.36: {("C", "transmit"): 48.68, ("C", "receive"): 45.03, ("Ku", "transmit"): 55.84, ("Ku", "receive"): 55.05},
    6.2: {("C", "transmit"): 49.94, ("C", "receive"): 46.30, ("Ku", "transmit"): 57.11, ("Ku", "receive"): 56.32},
    7.3: {("C", "transmit"): 51.36, ("C", "receive"): 47.71, ("Ku", "transmit"): 58.52, ("Ku", "receive"): 57.73},
    9.0: {("C", "transmit"): 53.18, ("C", "receive"): 49.53, ("Ku", "transmit"): 60.34, ("Ku", "receive"): 59.55},
    11.3: {("C", "transmit"): 55.15, ("C", "receive"): 51.51, ("Ku", "transmit"): 62.32, ("Ku", "receive"): 61.53},
}
DEFAULT_EFFICIENCY = 0.65


def _interpolate(points: list[tuple[float, float]], x: float) -> float:
    """Linear interpolation, the end values held beyond the range."""
    points = sorted(points)
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def antenna_gain_dbi(diameter_m: float, frequency_ghz: float, direction: Direction, band: str | None = None) -> float | None:
    """Gain from the methodology's table, interpolated in the diameter; None outside C/Ku or without that size."""
    key = (resolve_band(frequency_ghz, band) or "", direction)
    if key not in GAIN_REFERENCE_GHZ:
        return None
    sizes = [(d, g[key]) for d, g in _GAIN_TABLE.items() if key in g]
    if not sizes:
        return None
    # между размерами усиление растёт как 20·lg(D), поэтому интерполируем по этой величине
    g0 = _interpolate([(math.log10(d), gain) for d, gain in sizes], math.log10(diameter_m))
    return g0 + 20 * math.log10(frequency_ghz / GAIN_REFERENCE_GHZ[key])


def typical_antenna_efficiency(diameter_m: float, frequency_ghz: float, direction: Direction, band: str | None = None) -> float:
    """Aperture efficiency that gives the methodology's gain (0.65 outside C and Ku-band)."""
    key = (resolve_band(frequency_ghz, band) or "", direction)
    if key not in GAIN_REFERENCE_GHZ:
        return DEFAULT_EFFICIENCY
    efficiencies = [
        (d, 10 ** ((g[key] - 20 * math.log10(math.pi * d * GAIN_REFERENCE_GHZ[key] * 1e9 / LIGHT_SPEED)) / 10))
        for d, g in _GAIN_TABLE.items()
        if key in g
    ]
    return _interpolate(efficiencies, diameter_m)


# --- mispointing loss at the table frequencies: (D, C UL 6.2, C DL 3.8, Ku UL 13.5, Ku DL 11.2) ------------------------
_MISPOINT_REFERENCE_GHZ = {("C", "transmit"): 6.2, ("C", "receive"): 3.8, ("Ku", "transmit"): 13.5, ("Ku", "receive"): 11.2}
# Строки таблицы без системы сопровождения; диапазоны 0.6–0.9 и 0.9–1.2 м заданы одним значением на весь интервал
_MISPOINT_UNTRACKED: list[tuple[float, dict[tuple[str, str], float]]] = [
    (0.9, {("Ku", "transmit"): 0.29, ("Ku", "receive"): 0.20}),  # 0.6–0.9 м (в C-диапазоне значения нет)
    (1.2, {("C", "transmit"): 0.07, ("C", "receive"): 0.03, ("Ku", "transmit"): 0.35, ("Ku", "receive"): 0.24}),  # 0.9–1.2 м
    (1.8, {("C", "transmit"): 0.10, ("C", "receive"): 0.04, ("Ku", "transmit"): 0.47, ("Ku", "receive"): 0.32}),
    (2.4, {("C", "transmit"): 0.13, ("C", "receive"): 0.05, ("Ku", "transmit"): 0.61, ("Ku", "receive"): 0.42}),
    (3.7, {("C", "transmit"): 0.20, ("C", "receive"): 0.08, ("Ku", "transmit"): 0.97, ("Ku", "receive"): 0.67}),
    (4.5, {("C", "transmit"): 0.26, ("C", "receive"): 0.10, ("Ku", "transmit"): 1.23, ("Ku", "receive"): 0.85}),
]
TRACKING_FROM_DIAMETER_M = 6.0  # с этого размера в методике антенна с системой сопровождения (GS 7200, step-track)
TRACKED_MISPOINT_LOSS_DB = 0.12


def methodology_mispointing_loss_db(
    diameter_m: float, frequency_ghz: float, direction: Direction, band: str | None = None
) -> float | None:
    """
    Mispointing loss from the methodology's table (None outside C and Ku-band).
    Between the sizes it is interpolated; it scales as f² from the table frequency; between 4.5 m and 6 m it keeps
    growing in proportion to the diameter (as in the table) and from 6 m the tracking system holds it at 0.12 dB.
    """
    key = (resolve_band(frequency_ghz, band) or "", direction)
    if key not in _MISPOINT_REFERENCE_GHZ:
        return None
    if diameter_m >= TRACKING_FROM_DIAMETER_M:
        return TRACKED_MISPOINT_LOSS_DB
    points = [(d, row[key]) for d, row in _MISPOINT_UNTRACKED if key in row]
    if diameter_m <= points[0][0]:
        base = points[0][1]
    elif diameter_m <= points[-1][0]:
        base = _interpolate(points, diameter_m)
    else:
        base = points[-1][1] * diameter_m / points[-1][0]
    return base * (frequency_ghz / _MISPOINT_REFERENCE_GHZ[key]) ** 2


# --- coupling loss ---------------------------------------------------------------------------------------------------


def typical_coupling_loss_db(station_type: str) -> float:
    """Coupling loss of a VSAT (0.3 dB), of a HUB (1 dB) or of a DEFAULT station (0.5 dB)."""
    try:
        return COUPLING_LOSS_DB[station_type]
    except KeyError:
        raise ValueError(f"Unknown station type '{station_type}'. Available: {list(STATION_TYPES)}") from None


# --- interference densities and the LNB ----------------------------------------------------------------------------


TYPICAL_ADJACENT_CHANNEL_DBHZ = 142.0
TYPICAL_ADJACENT_SATELLITE_DBHZ = 100.0
TYPICAL_CO_CHANNEL_DBHZ = {"C": 96.0, "Ku": 106.0}
TYPICAL_HPA_C_OVER_IMO_DBHZ = 140.0


def typical_co_channel_dbhz(frequency_ghz: float, band: str | None = None) -> float | None:
    """Cross-polar / co-channel density: 106 in Ku-band, 96 in C-band, None for the other bands (no figure)."""
    return TYPICAL_CO_CHANNEL_DBHZ.get(resolve_band(frequency_ghz, band) or "")


LNB_NOISE_FIGURE_DB = {"C": 0.5, "Ku": 1.0}
LNB_FALLBACK_NOISE_FIGURE_DB = 1.0


def typical_lnb_noise_figure_db(frequency_ghz: float, band: str | None = None) -> float:
    return LNB_NOISE_FIGURE_DB.get(resolve_band(frequency_ghz, band) or "", LNB_FALLBACK_NOISE_FIGURE_DB)


# --- HPA output back-off ------------------------------------------------------------------------------------------


def typical_hpa_output_backoff_db(carriers_per_hpa: int, modulation: str, fec_rate: str) -> float:
    """
    0 dB for one carrier per HPA, 1 dB for several — for every ModCod, as the methodology and SatMaster Pro take it. What a
    16APSK or higher carrier needs on a TWTA in addition is `measured_hpa_output_backoff_db`: it is only reported, not added.
    """
    return 0.0 if carriers_per_hpa <= 1 else 1.0


def measured_hpa_output_backoff_db(modulation: str, fec_rate: str) -> float:
    """The single-carrier output back-off measured on a TWTA (EBU Technical Review 2007) for 16APSK and higher; 0 below."""
    if modulation in ("QPSK", "8PSK", "8APSK"):
        return 0.0
    return single_carrier_twta_raw_obo_db(modulation, fec_rate) or 0.0
