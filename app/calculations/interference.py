"""
Spectral overlap of an interfering carrier with the wanted carrier.

C/I is the ratio of the total carrier power to the total interferer power, each over its own
bandwidth. Only the part of the interferer that falls inside the wanted carrier's band adds
noise to the demodulator. With a flat power spectral density (the usual assumption):
    in-band share  = overlap / interferer bandwidth
    C/I (in-band)  = C/I − 10·log10(share)
so an interferer wider than the carrier is diluted, a narrower one fully overlapping is not,
and one outside the carrier band does not interfere at all.
"""
import math

from app.validation.validators import validate_finite, validate_positive_finite


def spectral_overlap_fraction(
    carrier_bandwidth_hz: float,
    interferer_bandwidth_hz: float,
    center_offset_hz: float = 0.0,
) -> float:
    """
    Fraction (0…1) of the interferer's power that falls inside the carrier band.

    Args:
        carrier_bandwidth_hz: Occupied bandwidth of the wanted carrier. Must be > 0.
        interferer_bandwidth_hz: Occupied bandwidth of the interferer. Must be > 0.
        center_offset_hz: Interferer centre frequency minus carrier centre frequency (may be negative).
    """
    validate_positive_finite(
        carrier_bandwidth_hz=carrier_bandwidth_hz, interferer_bandwidth_hz=interferer_bandwidth_hz
    )
    validate_finite(center_offset_hz=center_offset_hz)

    low = max(-carrier_bandwidth_hz / 2, center_offset_hz - interferer_bandwidth_hz / 2)
    high = min(carrier_bandwidth_hz / 2, center_offset_hz + interferer_bandwidth_hz / 2)
    return max(0.0, high - low) / interferer_bandwidth_hz


def in_band_c_over_i_db(total_c_over_i_db: float, overlap_fraction: float) -> float | None:
    """
    C/I seen by the demodulator after accounting for spectral overlap.

    Returns None when there is no overlap (the interferer does not affect the carrier).
    """
    validate_finite(total_c_over_i_db=total_c_over_i_db)
    if not 0.0 <= overlap_fraction <= 1.0:
        raise ValueError(f"overlap_fraction must be in [0, 1], got {overlap_fraction}")
    if overlap_fraction == 0.0:
        return None
    return total_c_over_i_db - 10 * math.log10(overlap_fraction)
