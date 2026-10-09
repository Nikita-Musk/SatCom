import math
from ..validation.validators import (
    validate_positive_finite,
    validate_non_negative,
    validate_range,
    validate_finite,
)
from dataclasses import dataclass
from app.calculations.constants import LIGHT_SPEED

@dataclass(frozen=True)
class PointingResult:
    """Result of antenna pointing calculation."""
    beamwidth_3db_deg: float    # ширина луча по уровню -3дБ
    pointing_error_deg: float   # ошибка указания антенны
    pointing_loss_db: float     # потери из-за ошибки указания

def calculate_beamwidth_3db(
    diameter_m: float,
    frequency_ghz: float,
    beamwidth_constant: float = 70.0,
) -> float:
    """
    Calculate 3dB beamwidth of parabolic antenna.

    Standard formula for parabolic reflector:
        θ_3dB = K * λ / D

    where K = 70 (empirical constant for parabolic antenna),
    λ = c / f (wavelength in meters),
    D = antenna diameter in meters.

    Args:
        diameter_m: Antenna diameter in meters. Must be > 0.
        frequency_ghz: Carrier frequency in GHz. Must be > 0.
        beamwidth_constant: Empirical constant K. Default 70.
                            Range 65–75 depending on illumination taper.

    Returns:
        3dB beamwidth in degrees.

    Example:
        >>> calculate_beamwidth_3db(1.2, 12.0)
        1.46
    """

    validate_positive_finite(diameter_m=diameter_m, frequency_ghz=frequency_ghz)
    validate_range(beamwidth_constant, 60.0, 80.0, "beamwidth_constant")

    frequency_hz = frequency_ghz * 1e9
    wavelength_m = LIGHT_SPEED / frequency_hz

    return round(beamwidth_constant * wavelength_m / diameter_m, 3)

def calculate_pointing_loss(
    pointing_error_deg: float,
    beamwidth_3db_deg: float,
) -> float:
    """
    Calculate antenna gain loss due to pointing error.

    Uses Gaussian beam approximation valid within main lobe:
        L_point = 12 * (θ_error / θ_3dB)²

    This formula is accurate for pointing errors up to ~0.5 * θ_3dB.
    Beyond that, sidelobe effects dominate and this formula overestimates loss.

    Args:
        pointing_error_deg: Antenna pointing error in degrees. Must be >= 0.
                            0° = perfect pointing (no loss).
        beamwidth_3db_deg: Antenna 3dB beamwidth in degrees. Must be > 0.

    Returns:
        Pointing loss in dB (always >= 0).

    Raises:
        ValueError: If pointing_error > 0.7 * beamwidth (outside valid range).
    """
    validate_non_negative(pointing_error_deg=pointing_error_deg)
    validate_positive_finite(beamwidth_3db_deg=beamwidth_3db_deg)

    # Предупреждение: формула Гаусса теряет точность за пределами главного лепестка
    max_valid_error = 0.7 * beamwidth_3db_deg
    if pointing_error_deg > max_valid_error:
        raise ValueError(
            f"Pointing error {pointing_error_deg}° exceeds valid range "
            f"({max_valid_error:.2f}° = 0.7 * beamwidth). "
            f"Gaussian approximation not valid outside main lobe."
        )

    loss = 12.0 * (pointing_error_deg / beamwidth_3db_deg) ** 2
    return round(loss, 3)

def calculate_pointing_result(
    diameter_m: float,
    frequency_ghz: float,
    pointing_error_deg: float,
    beamwidth_constant: float = 70.0,
) -> PointingResult:
    """
    Calculate full pointing result: beamwidth, error, loss.

    Convenience function that combines beamwidth and pointing loss calculation.

    Args:
        diameter_m: Antenna diameter in meters.
        frequency_ghz: Carrier frequency in GHz.
        pointing_error_deg: Pointing error in degrees. Must be >= 0.
        beamwidth_constant: Empirical constant K. Default 70.

    Returns:
        PointingResult with beamwidth, error and loss.
    """
    beamwidth = calculate_beamwidth_3db(diameter_m, frequency_ghz, beamwidth_constant)
    loss = calculate_pointing_loss(pointing_error_deg, beamwidth)

    return PointingResult(
        beamwidth_3db_deg=beamwidth,
        pointing_error_deg=pointing_error_deg,
        pointing_loss_db=loss,
    )

def calculate_max_pointing_error(
    beamwidth_3db_deg: float,
    max_acceptable_loss_db: float,
) -> float:
    """
    Calculate maximum allowable pointing error for given loss budget.

    Inverse of pointing_loss formula:
        θ_max = θ_3dB * sqrt(L_max / 12)

    Useful for antenna mount specification:
    "What pointing accuracy do I need to keep loss below X dB?"

    Args:
        beamwidth_3db_deg: Antenna 3dB beamwidth in degrees.
        max_acceptable_loss_db: Maximum acceptable pointing loss in dB.

    Returns:
        Maximum pointing error in degrees.
    """
    validate_positive_finite(beamwidth_3db_deg=beamwidth_3db_deg)
    validate_positive_finite(max_acceptable_loss_db=max_acceptable_loss_db)

    return round(beamwidth_3db_deg * math.sqrt(max_acceptable_loss_db / 12.0), 3)
