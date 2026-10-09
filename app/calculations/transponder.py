"""
Transponder and carrier bookkeeping of a bent-pipe link budget.

Conventions (ITU/SatMaster style):
  * noise bandwidth NB = symbol rate, so "C/N" here is Es/No and C/N = C/No − NB;
  * a carrier is a share of the transponder: its input back-off per carrier differs from the
    total input back-off of the transponder by the same amount as its output back-off per carrier
    differs from the total output back-off (linear operating region);
  * interference is given as a density at saturation (Csat/Io, dB·Hz) and scaled by the carrier's back-off.
Formulas and their numerical verification: .claude/reference/satmaster_report_analysis.md
"""
import math

from app.calculations.constants import BOLTZMANN_DB
from app.validation.validators import validate_finite, validate_positive_finite

HOURS_PER_YEAR = 8766.0  # 365.25 суток
HOURS_PER_MONTH = HOURS_PER_YEAR / 12


def noise_bandwidth_dbhz(symbol_rate_sps: float) -> float:
    """Noise bandwidth in dB·Hz: the symbol rate."""
    validate_positive_finite(symbol_rate_sps=symbol_rate_sps)
    return 10 * math.log10(symbol_rate_sps)


def effective_sfd_dbw_m2(
    sfd_reference_dbw_m2: float,
    g_over_t_db_k: float,
    g_over_t_reference_db_k: float,
    attenuator_pad_db: float = 0.0,
) -> float:
    """
    Saturation flux density at the station location.

    Better satellite sensitivity than the reference (higher G/T) lowers the flux needed; an
    attenuator pad (gain step) raises it:   SFD = SFD_ref − (G/T − G/T_ref) + pad.
    """
    validate_finite(
        sfd_reference_dbw_m2=sfd_reference_dbw_m2,
        g_over_t_db_k=g_over_t_db_k,
        g_over_t_reference_db_k=g_over_t_reference_db_k,
        attenuator_pad_db=attenuator_pad_db,
    )
    return sfd_reference_dbw_m2 - (g_over_t_db_k - g_over_t_reference_db_k) + attenuator_pad_db


def spreading_loss_db(distance_km: float) -> float:
    """Spherical spreading loss 10·log10(4π·d²) with d in metres (FSPL minus the 1 m² antenna gain)."""
    validate_positive_finite(distance_km=distance_km)
    return 10 * math.log10(4 * math.pi * (distance_km * 1000.0) ** 2)


def gain_1m2_db(frequency_ghz: float) -> float:
    """Gain of a 1 m² isotropic aperture, 10·log10(4π/λ²)."""
    validate_positive_finite(frequency_ghz=frequency_ghz)
    wavelength_m = 299792458.0 / (frequency_ghz * 1e9)
    return 10 * math.log10(4 * math.pi / wavelength_m**2)


def uplink_eirp_for_saturation_dbw(
    effective_sfd_dbw_m2: float, distance_km: float, losses_db: float
) -> float:
    """Station EIRP that drives the transponder to saturation: SFD + spreading loss + clear-sky losses."""
    validate_finite(effective_sfd_dbw_m2=effective_sfd_dbw_m2, losses_db=losses_db)
    return effective_sfd_dbw_m2 + spreading_loss_db(distance_km) + losses_db


def thermal_c_over_no_dbhz(
    eirp_dbw: float,
    path_losses_db: float,
    g_over_t_db_k: float,
) -> float:
    """C/No = EIRP − losses + G/T − k   (k = −228.6 dBW/K/Hz)."""
    validate_finite(eirp_dbw=eirp_dbw, path_losses_db=path_losses_db, g_over_t_db_k=g_over_t_db_k)
    return eirp_dbw - path_losses_db + g_over_t_db_k - BOLTZMANN_DB


def carrier_power_share(input_backoff_per_carrier_db: float, input_backoff_total_db: float) -> float:
    """
    Fraction of the transponder's power used by the carrier.

    The transponder's total back-off describes the fully loaded operating point; a carrier driven
    harder than its equal share (smaller back-off per carrier) takes a larger fraction:
        share = 10^(−(IBO_carrier − IBO_total)/10)
    """
    validate_finite(
        input_backoff_per_carrier_db=input_backoff_per_carrier_db,
        input_backoff_total_db=input_backoff_total_db,
    )
    return 10 ** (-(input_backoff_per_carrier_db - input_backoff_total_db) / 10)


def interference_c_over_i_db(
    csat_over_io_dbhz: float, noise_bandwidth_dbhz_value: float, backoff_per_carrier_db: float
) -> float:
    """
    C/I from an interference density at saturation: Csat/Io − NB − back-off per carrier.
    An infinite density means "no such interference" and gives an infinite C/I.
    """
    validate_finite(
        noise_bandwidth_dbhz_value=noise_bandwidth_dbhz_value,
        backoff_per_carrier_db=backoff_per_carrier_db,
    )
    if csat_over_io_dbhz == math.inf:
        return math.inf
    validate_finite(csat_over_io_dbhz=csat_over_io_dbhz)
    return csat_over_io_dbhz - noise_bandwidth_dbhz_value - backoff_per_carrier_db


def link_downtime_hours(availability_pct: float, hours_per_period: float = HOURS_PER_YEAR) -> float:
    """Expected outage time for an availability over a period (default: an average year)."""
    validate_finite(availability_pct=availability_pct, hours_per_period=hours_per_period)
    if not 0.0 <= availability_pct <= 100.0:
        raise ValueError(f"availability_pct must be in [0, 100], got {availability_pct}")
    return (100.0 - availability_pct) / 100.0 * hours_per_period


def worst_month_unavailability_pct(
    annual_unavailability_pct: float, q1: float = 2.85, beta: float = 0.13
) -> float:
    """
    Unavailability in the worst month for a given average-year unavailability (ITU-R P.841-4).

    The time percentage exceeded in the worst month is p_w = Q(p)·p with Q(p) = Q1·p^(−β);
    Q1 = 2.85 and β = 0.13 are the global values of the recommendation (they were recovered from
    SatMaster output and agree with it to four digits).
    """
    validate_positive_finite(annual_unavailability_pct=annual_unavailability_pct, q1=q1)
    validate_finite(beta=beta)
    return min(100.0, q1 * math.pow(annual_unavailability_pct, 1.0 - beta))


def split_unavailability(
    overall_availability_pct: float, uplink_unavailability_pct: float
) -> float:
    """
    Downlink unavailability (%) such that the two legs together give the overall availability:
        (1 − p_up)(1 − p_down) = overall availability.
    """
    validate_finite(
        overall_availability_pct=overall_availability_pct,
        uplink_unavailability_pct=uplink_unavailability_pct,
    )
    if not 0.0 < overall_availability_pct < 100.0:
        raise ValueError("overall availability must be between 0 and 100 %")
    total_unavailability = 100.0 - overall_availability_pct
    if not 0.0 <= uplink_unavailability_pct < total_unavailability:
        raise ValueError(
            f"uplink unavailability must be in [0, {total_unavailability:g}) for an overall availability "
            f"of {overall_availability_pct:g} %"
        )
    up_avail = 1.0 - uplink_unavailability_pct / 100.0
    down_avail = (overall_availability_pct / 100.0) / up_avail
    return (1.0 - down_avail) * 100.0
