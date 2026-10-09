"""
Reference radiation patterns of earth-station antennas (ITU-R).

Sidelobe envelopes (all gains in dBi, off-axis angle phi in degrees):
  S.465-6  — coordination / interference assessment, 2–31 GHz
  S.580-6  — design objective for new GSO earth-station antennas (D/λ ≥ 50)
  S.731-1  — cross-polarized pattern
Inside phi_min the main lobe is modelled as in S.1428-1:
  G = Gmax − 2.5e-3·(D·phi/λ)²,  not lower than the envelope value at phi_min.
Formulas and sources: .claude/reference/itu_antenna_patterns.md
"""
import math
from collections.abc import Callable

from app.validation.validators import validate_finite, validate_positive_finite, validate_range


def _validate(off_axis_deg: float, d_over_lambda: float, g_max_dbi: float) -> float:
    validate_range(off_axis_deg, -180.0, 180.0, "off_axis_deg")
    validate_positive_finite(d_over_lambda=d_over_lambda)
    validate_finite(g_max_dbi=g_max_dbi)
    return abs(off_axis_deg)


def s465_phi_min_deg(d_over_lambda: float) -> float:
    """phi_min of ITU-R S.465-6."""
    if d_over_lambda >= 50:
        return max(1.0, 100.0 / d_over_lambda)
    return max(2.0, 114.0 * math.pow(d_over_lambda, -1.09))


def s580_phi_min_deg(d_over_lambda: float) -> float:
    """phi_min of ITU-R S.580-6 (and of the S.731 cross-polar pattern)."""
    return max(1.0, 100.0 / d_over_lambda)


def _s465_envelope(phi: float) -> float:
    return 32.0 - 25.0 * math.log10(phi) if phi < 48.0 else -10.0


def _s580_envelope(phi: float) -> float:
    if phi <= 20.0:
        return 29.0 - 25.0 * math.log10(phi)
    if phi < 26.3:
        return -3.5
    return _s465_envelope(phi)


def _with_main_lobe(
    phi: float,
    d_over_lambda: float,
    g_max_dbi: float,
    phi_min: float,
    envelope: Callable[[float], float],
) -> float:
    if phi < phi_min:
        main_lobe = g_max_dbi - 2.5e-3 * (d_over_lambda * phi) ** 2
        return min(g_max_dbi, max(main_lobe, envelope(phi_min)))
    return min(g_max_dbi, envelope(phi))


def s465_gain_dbi(off_axis_deg: float, d_over_lambda: float, g_max_dbi: float) -> float:
    """Co-polar gain per ITU-R S.465-6 (sidelobe envelope) at the given off-axis angle."""
    phi = _validate(off_axis_deg, d_over_lambda, g_max_dbi)
    return _with_main_lobe(phi, d_over_lambda, g_max_dbi, s465_phi_min_deg(d_over_lambda), _s465_envelope)


def s580_gain_dbi(off_axis_deg: float, d_over_lambda: float, g_max_dbi: float) -> float:
    """
    Co-polar gain per ITU-R S.580-6 design objective (S.465-6 beyond 26.3°).
    S.580 applies to D/λ ≥ 50; for smaller antennas S.465-6 is used.
    """
    if d_over_lambda < 50:
        return s465_gain_dbi(off_axis_deg, d_over_lambda, g_max_dbi)
    phi = _validate(off_axis_deg, d_over_lambda, g_max_dbi)
    return _with_main_lobe(phi, d_over_lambda, g_max_dbi, s580_phi_min_deg(d_over_lambda), _s580_envelope)


def _s731_envelope(phi: float) -> float:
    if phi <= 7.0:
        return 23.0 - 20.0 * math.log10(phi)
    if phi <= 26.3:
        return 20.2 - 16.7 * math.log10(phi)
    return _s465_envelope(phi)


def s731_cross_polar_gain_dbi(off_axis_deg: float, d_over_lambda: float, g_max_dbi: float) -> float:
    """
    Cross-polar gain per ITU-R S.731-1. Inside phi_r (= max(1°, 100 λ/D)) the value at phi_r is used;
    the on-axis cross-polar discrimination is a separate antenna parameter.
    """
    phi = _validate(off_axis_deg, d_over_lambda, g_max_dbi)
    phi_r = s580_phi_min_deg(d_over_lambda)
    return min(g_max_dbi, _s731_envelope(max(phi, phi_r)))
