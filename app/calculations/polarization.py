import math
from dataclasses import dataclass
from ..validation.validators import validate_range, validate_non_negative
from app.calculations.constants import TYPICAL_XPI_DB


@dataclass(frozen=True)
class PolarizationResult:
    """Result of polarization loss calculation."""
    polarization_error_deg: float   # ошибка поляризации в градусах
    polarization_loss_db: float     # потери поляризации в дБ
    cross_pol_isolation_db: float   # кросс-поляризационная изоляция


def calculate_polarization_loss(
    polarization_error_deg: float,
) -> float:
    """
    Calculate signal loss due to polarization mismatch.

    Formula:
        L_pol = -20 * log10(cos(θ_error))

    Physical meaning:
    - 0°  mismatch → 0.00 dB loss (perfect alignment)
    - 5°  mismatch → 0.03 dB loss (negligible)
    - 10° mismatch → 0.13 dB loss (acceptable)
    - 20° mismatch → 0.54 dB loss (noticeable)
    - 45° mismatch → 3.01 dB loss (half power)
    - 90° mismatch → infinite loss (full orthogonality)

    In practice polarization error for properly installed
    equipment is 0–10° giving 0–0.13 dB loss.

    Args:
        polarization_error_deg: Polarization mismatch angle in degrees.
                                Must be in [0, 89.9].
                                90° = complete orthogonality (infinite loss).

    Returns:
        Polarization loss in dB (always >= 0).

    Raises:
        ValueError: If polarization_error_deg is outside [0, 89.9].
    """
    
    validate_range(polarization_error_deg, 0.0, 89.9, "polarization_error_deg")
    if polarization_error_deg == 0.0:
        return 0.0
    
    error_rad = math.radians(polarization_error_deg)
    loss = -20.0 * math.log10(math.cos(error_rad))
    return round(loss, 3)

def calculate_cross_pol_isolation(
    polarization_error_deg: float,
) -> float:
    """
    Calculate cross-polarization isolation (XPI).

    XPI shows how well the wanted polarization is isolated
    from the orthogonal (unwanted) polarization.

    Formula:
        XPI = -20 * log10(tan(θ_error))

    Args:
        polarization_error_deg: Polarization mismatch in degrees.
                                Must be in (0, 89.9].

    Returns:
        Cross-polarization isolation in dB.
    """

    validate_range(polarization_error_deg, 0.01, 89.9, "polarization_error_deg")

    error_rad = math.radians(polarization_error_deg)
    xpi = -20.0 * math.log10(math.tan(error_rad))
    return round(xpi, 2)

def calculate_polarization_result(
    polarization_error_deg: float,
) -> PolarizationResult:
    """
    Calculate full polarization result: loss and XPI.

    Args:
        polarization_error_deg: Polarization mismatch in degrees. Must be in [0, 89.9].

    Returns:
        PolarizationResult with loss and cross-pol isolation.
    """

    validate_range(polarization_error_deg, 0.0, 89.9, "polarization_error_deg")

    loss = calculate_polarization_loss(polarization_error_deg)
    xpi = (
        calculate_cross_pol_isolation(polarization_error_deg)
        if polarization_error_deg > 0
        else 999.0   # бесконечность — идеальная изоляция
    )

    return PolarizationResult(
        polarization_error_deg=polarization_error_deg,
        polarization_loss_db=loss,
        cross_pol_isolation_db=xpi,
    )

    return PolarizationResult(
        polarization_error_deg=polarization_error_deg,
        polarization_loss_db=loss,
        cross_pol_isolation_db=xpi,
    )