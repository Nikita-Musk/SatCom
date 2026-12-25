import math
from .constants import BOLTZMANN_DB
from ..validation.validators import validate_finite, validate_positive_finite, validate_non_negative

def calculate_cn(
        eirp_dbw: float,
        fspl_db: float,
        g_over_t_db_k: float,
        bandwidth_hz: float,
        additional_losses_db: float = 0.0,
) -> float:
    """
    Calculate Carrier-to-Noise Ratio (C/N).

    Full link budget equation:
        C/N = EIRP - FSPL - additional_losses + G/T - k - B

    where k = Boltzmann constant = -228.6 dBW/K/Hz
        B = noise bandwidth in dBHz

    Args:
        eirp_dbw: Effective Isotropic Radiated Power in dBW.
        fspl_db: Free Space Path Loss in dB. Must be > 0.
        g_over_t_db_k: Receive system figure of merit G/T in dB/K.
        bandwidth_hz: Noise bandwidth in Hz. Must be > 0.
        additional_losses_db: Rain fade, pointing loss, etc. in dB.
        Must be >= 0. Default 0.0.

    Returns:
        C/N in dB.

    Raises:
        ValueError: If any parameter fails validation.
    """
    validate_finite(eirp_dbw=eirp_dbw, g_over_t_db_k=g_over_t_db_k)
    validate_positive_finite(bandwidth_hz=bandwidth_hz, fspl_db=fspl_db)
    validate_non_negative(additional_losses_db=additional_losses_db)

    bandwidth_db = 10 * math.log10(bandwidth_hz)

    return (
        eirp_dbw
        - fspl_db
        - additional_losses_db
        + g_over_t_db_k
        - BOLTZMANN_DB
        - bandwidth_db
    )

def combine_cn_db(*cn_values_db: float) -> float:
    """
    Combine carrier-to-noise ratios of independent noise contributions.

    Noise powers add, so the inverse linear C/N values add:
        1/(C/N)_total = Σ 1/(C/N)_i

    Typical use: total C/N of a bent-pipe link from the uplink and downlink C/N.

    A value of +infinity means "this contribution adds no noise" (e.g. no intermodulation with a
    single carrier) and is ignored; if all values are infinite the result is +infinity.

    Args:
        *cn_values_db: Two or more C/N values in dB (may be negative or +inf).

    Returns:
        Total C/N in dB.

    Raises:
        ValueError: If fewer than two values are given, or a value is NaN or -inf.
    """
    if len(cn_values_db) < 2:
        raise ValueError("At least two C/N values are required")
    for index, value in enumerate(cn_values_db):
        if math.isnan(value) or value == -math.inf:
            raise ValueError(f"Parameter cn_values_db[{index}] must not be NaN or -inf, got {value}")

    inverse_sum = sum(10 ** (-value / 10) for value in cn_values_db if value != math.inf)
    return math.inf if inverse_sum == 0 else -10 * math.log10(inverse_sum)
