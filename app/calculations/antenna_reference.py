"""
Reference table of published earth-station antennas (vendor datasheets)

A CPI 3.8 m C-band entry quoted by a web search (Tx 46.5 dBi, i.e. an efficiency of 0.75) was left out: it could not be
verified and does not agree with the other antennas. and what can be derived from it.

The table is evidence for the typical values used when the user does not enter his own, not a catalogue to
select from. `verified` means the numbers were read in the datasheet itself; otherwise they come from the
vendor's product page as quoted in a web search and should be checked against the datasheet.

What the datasheets say, and do not say:
  * Efficiency. Midband gains give an aperture efficiency of 0.63–0.69 for all of them (see `efficiency`):
    the constant 0.65 used as the AUTO value is supported.
  * Feed losses. The gain is quoted at the antenna flange, the feed/OMT insertion loss is inside it and is not
    published separately: see station_losses.py for the component datasheets.
  * Antenna noise temperature. It is published per elevation. Subtracting the clear-sky noise (ITU-R P.676 gaseous
    absorption, zenith 0.04 dB at 4 GHz and 0.10 dB at 12 GHz, T_m = 275 K, cosmic background 2.725 K) leaves the noise
    picked up by spillover and the ground: between 35 and 39 K in C-band (mean 37.5, taken as 38 K) and a median of 21 K in Ku-band (7–41 K, the
    vendors differ widely). These are the AUTO spillover noise per band.
  * Pointing accuracy is not published for fixed antennas (only the mount's adjustment ranges), see station_losses.py.
"""
import math
from dataclasses import dataclass

from app.calculations.constants import LIGHT_SPEED


@dataclass(frozen=True)
class ReferenceAntenna:
    model: str
    source: str
    diameter_m: float
    band: str
    rx_band_ghz: tuple[float, float]
    rx_gain_dbi: float
    tx_band_ghz: tuple[float, float]
    tx_gain_dbi: float
    # (угол места °, шумовая температура антенны K) в ясную погоду
    noise_k_by_elevation: tuple[tuple[float, float], ...]
    verified: bool

    def efficiency(self, direction: str) -> float:
        """Aperture efficiency from the midband gain: G / (π·D·f/c)²."""
        low, high = self.rx_band_ghz if direction == "receive" else self.tx_band_ghz
        gain = self.rx_gain_dbi if direction == "receive" else self.tx_gain_dbi
        ideal_db = 20 * math.log10(math.pi * self.diameter_m * (low + high) / 2 * 1e9 / LIGHT_SPEED)
        return 10 ** ((gain - ideal_db) / 10)


REFERENCE_ANTENNAS: tuple[ReferenceAntenna, ...] = (
    ReferenceAntenna(
        "General Dynamics (Prodelin) Series 1132, 1.2 m Ku, datasheet 1000-050 Rev. 01/12", "gdsatcom.com", 1.2, "Ku",
        (10.70, 11.70), 41.00, (12.75, 14.50), 43.00, ((20, 57.0), (30, 56.0)), True,
    ),
    ReferenceAntenna(
        "General Dynamics (Prodelin) Series 1184, 1.8 m C-band linear, datasheet 1000-036 Rev. 6/14", "gdsatcom.com", 1.8, "C",
        (3.625, 4.20), 35.50, (5.85, 6.425), 39.50, ((10, 56.0), (20, 49.0), (30, 47.0), (40, 46.0)), True,
    ),
    ReferenceAntenna(
        "General Dynamics (Prodelin) Series 1184, 1.8 m Ku, datasheet 1000-036 Rev. 6/14", "gdsatcom.com", 1.8, "Ku",
        (10.95, 12.75), 45.00, (13.75, 14.50), 46.50, ((10, 44.0), (20, 38.0), (30, 35.0), (40, 33.0)), True,
    ),
    ReferenceAntenna(
        "Norsat ES-100061, 3.7 m C-band (product page)", "norsat.com", 3.7, "C",
        (3.625, 4.20), 41.49, (5.85, 6.425), 45.74, ((10, 51.6), (20, 45.6), (40, 41.6)), False,
    ),
    ReferenceAntenna(
        "Norsat ES10KUB2, 2.4 m ring-focus Ku (product page)", "norsat.com", 2.4, "Ku",
        (10.95, 12.75), 47.8, (13.75, 14.50), 49.1, ((10, 48.0), (30, 38.0), (50, 34.0)), False,
    ),
)

# Затухание в газах в зените, дБ (ITU-R P.676, стандартная атмосфера); для шума неба при расчёте перелива
_ZENITH_GAS_DB = {"C": 0.04, "Ku": 0.10}
_MEAN_RADIATING_K = 275.0
_COSMIC_K = 2.725


def clear_sky_noise_k(band: str, elevation_deg: float) -> float:
    """Noise of the clear sky alone (no spillover) at the elevation, for the derivation above."""
    loss = 10 ** (_ZENITH_GAS_DB[band] / math.sin(math.radians(elevation_deg)) / 10)
    return _MEAN_RADIATING_K * (1 - 1 / loss) + _COSMIC_K / loss


def implied_spillover_k(antenna: ReferenceAntenna) -> list[float]:
    """Noise picked up besides the sky, at every published elevation."""
    return [t - clear_sky_noise_k(antenna.band, el) for el, t in antenna.noise_k_by_elevation]
