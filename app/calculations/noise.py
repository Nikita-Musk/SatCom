""" 
тестовая тема по идее должна идти перед расчетом g/t
noise_figure_db (из датащита)
        ↓
calculate_receiver_noise_temperature()  →  receiver_noise_temp_k
        ↓
calculate_system_noise_temperature()    →  system_noise_temp_k
        ↓
calculate_g_over_t()                    →  g/t в дБ/К
        ↓
calculate_cn()                          →  C/N в дБ
"""
from .constants import COSMIC_BACKGROUND_K, GROUND_NOISE_AT_ZERO_EFFICIENCY_K, MEAN_RADIATING_TEMPERATURE_K
from ..validation.validators import validate_non_negative, validate_positive_finite, validate_range


def calculate_receiver_noise_temperature(
    noise_figure_db: float,
) -> float:
    """
    Convert receiver noise figure to noise temperature.

    Args:
        noise_figure_db: Receiver noise figure in dB. Must be >= 0.
        0 dB means ideal (noiseless) receiver.

    Returns:
        Equivalent noise temperature in Kelvin.

    Raises:
        ValueError: If noise_figure_db is negative or non-finite.

    Example:
        >>> calculate_receiver_noise_temperature(3.0)
        288.6
    """
    validate_non_negative(noise_figure_db=noise_figure_db)

    noise_figure_linear = 10 ** (noise_figure_db / 10)
    # Reference temperature T0 = 290 K (ITU-R standard)
    return 290.0 * (noise_figure_linear - 1)


def calculate_system_noise_temperature(
    antenna_noise_temp_k: float,
    receiver_noise_temp_k: float,
    line_loss_db: float = 0.0,
) -> float:
    """
    Calculate total system noise temperature.

    Accounts for antenna noise, feedline losses, and receiver noise.
    Uses Friis formula for cascaded noise.

    Args:
        antenna_noise_temp_k: Antenna noise temperature in Kelvin. Must be > 0.
        receiver_noise_temp_k: Receiver noise temperature in Kelvin. Must be > 0.
        line_loss_db: Feedline loss between antenna and receiver in dB.
        Must be >= 0. Default 0.0 (lossless line).

    Returns:
        Total system noise temperature in Kelvin.

    Raises:
        ValueError: If any parameter fails validation.

    Example:
        >>> round(calculate_system_noise_temperature(35.0, 288.6, 0.5), 1)
        355.2
    """
    validate_positive_finite(
        antenna_noise_temp_k=antenna_noise_temp_k,
        receiver_noise_temp_k=receiver_noise_temp_k,
    )
    validate_non_negative(line_loss_db=line_loss_db)

    line_loss_linear = 10 ** (line_loss_db / 10)
    # Friis: feedline adds (L-1)*T0 noise, attenuates antenna noise
    feedline_noise = (line_loss_linear - 1) * 290.0
    return (
        antenna_noise_temp_k / line_loss_linear
        + feedline_noise
        + receiver_noise_temp_k
    )


def calculate_antenna_noise_under_attenuation(
    clear_sky_temp_k: float,
    attenuation_db: float,
    mean_radiating_temp_k: float = MEAN_RADIATING_TEMPERATURE_K,
) -> float:
    """
    Antenna noise temperature when rain/clouds attenuate the downlink signal.

    The same medium that attenuates the signal radiates thermal noise, so the sky
    noise rises with the attenuation A (see ITU-R P.618, sky noise from rain):
        T_a = T_clear / L + T_mr * (1 - 1/L),   L = 10^(A/10)

    Args:
        clear_sky_temp_k: Antenna noise temperature in clear sky, K. Must be > 0.
        attenuation_db: Precipitation + cloud attenuation on the path, dB. Must be >= 0.
        mean_radiating_temp_k: Mean radiating temperature of the medium, K (default 275).

    Returns:
        Antenna noise temperature in K (equals clear_sky_temp_k when attenuation is 0).
    """
    validate_positive_finite(clear_sky_temp_k=clear_sky_temp_k, mean_radiating_temp_k=mean_radiating_temp_k)
    validate_non_negative(attenuation_db=attenuation_db)

    inverse_loss = 10 ** (-attenuation_db / 10)
    return clear_sky_temp_k * inverse_loss + mean_radiating_temp_k * (1 - inverse_loss)


def calculate_clear_sky_antenna_noise(
    gaseous_attenuation_db: float,
    mean_radiating_temp_k: float,
    spillover_k: float = 0.0,
    cosmic_background_k: float = COSMIC_BACKGROUND_K,
) -> float:
    """
    Antenna noise temperature in clear sky when it is not measured.

    The atmosphere (attenuation A_gas) radiates and attenuates the cosmic background:
        T_sky = T_mr·(1 − 1/L) + T_cosmic/L,   L = 10^(A_gas/10)
    and the antenna adds ground and feed spillover (a typical 30 K for a prime-focus or offset dish).

    Args:
        gaseous_attenuation_db: Gaseous attenuation of the path, dB. Must be >= 0.
        mean_radiating_temp_k: Mean radiating temperature of the atmosphere, K.
        spillover_k: Noise from the ground and feed spillover, K.
        cosmic_background_k: Cosmic background temperature, K (0 when the noise chain adds it later).
    """
    validate_non_negative(
        gaseous_attenuation_db=gaseous_attenuation_db, spillover_k=spillover_k, cosmic_background_k=cosmic_background_k
    )
    validate_positive_finite(mean_radiating_temp_k=mean_radiating_temp_k)
    inverse_loss = 10 ** (-gaseous_attenuation_db / 10)
    sky = mean_radiating_temp_k * (1 - inverse_loss) + cosmic_background_k * inverse_loss
    return sky + spillover_k


def calculate_ground_noise_k(efficiency: float) -> float:
    """
    Antenna noise that does not come from the sky (ground and feed spillover): 90·(1 − η), K. A less efficient antenna
    sees more of the warm ground; it does not depend on the elevation (SatMaster Pro reports, 11 points).
    """
    validate_range(efficiency, 0.0, 1.0, "efficiency")
    return GROUND_NOISE_AT_ZERO_EFFICIENCY_K * (1.0 - efficiency)


# Температура дождя по приземной температуре воздуха: Tm = 131.2 + 0.536·Ts. Калибровка по пяти станциям отчётов SatMaster Pro
# (от холодного климата до тропического; остаток не более 4.4 К); у ITU-R P.372 / Маралю Tm = 1.12·Ts − 50 К даёт на 5–13 К ниже
RAIN_TEMPERATURE_INTERCEPT_K = 131.2
RAIN_TEMPERATURE_SLOPE = 0.536


def calculate_rain_mean_radiating_temperature_k(surface_temperature_k: float) -> float:
    """Mean radiating temperature of rain and clouds from the surface temperature of the station, K (SatMaster-calibrated)."""
    validate_positive_finite(surface_temperature_k=surface_temperature_k)
    return RAIN_TEMPERATURE_INTERCEPT_K + RAIN_TEMPERATURE_SLOPE * surface_temperature_k
