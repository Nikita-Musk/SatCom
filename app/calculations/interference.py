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


def adjacent_satellite_density_dbhz(
    neighbour_bandwidth_hz: float,
    discrimination_db: float,
    path_difference_db: float = 0.0,
    power_offset_db: float = 0.0,
    overlap_fraction: float = 1.0,
) -> float:
    """
    Csat/ASIo (dB·Hz) of one neighbouring satellite network.

    The neighbour's carrier spreads its power evenly over its band, so against the wanted
    transponder's saturated carrier the interference density is
        Csat/Io = 10·log10(B_neighbour) + discrimination + path_difference − power_offset − 10·log10(share)
    where the discrimination is the station antenna's boresight gain minus its gain towards the
    neighbour (co- or cross-polar pattern), the path difference is the neighbour's free-space loss
    minus the wanted one (downlink; zero on the uplink, where the interferer's signal travels the
    same path to the wanted satellite), and the power offset is how much stronger the neighbour's
    saturated carrier is than the wanted one (negative = weaker). Atmosphere, pointing and
    coupling losses act on both signals alike and cancel. With no spectral overlap there is no
    interference (+inf).
    """
    validate_positive_finite(neighbour_bandwidth_hz=neighbour_bandwidth_hz)
    validate_finite(
        discrimination_db=discrimination_db, path_difference_db=path_difference_db, power_offset_db=power_offset_db
    )
    if not 0.0 <= overlap_fraction <= 1.0:
        raise ValueError(f"overlap_fraction must be in [0, 1], got {overlap_fraction}")
    if overlap_fraction == 0.0:
        return math.inf
    return (
        10 * math.log10(neighbour_bandwidth_hz)
        + discrimination_db
        + path_difference_db
        - power_offset_db
        - 10 * math.log10(overlap_fraction)
    )
