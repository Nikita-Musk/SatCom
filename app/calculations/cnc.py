"""
Carrier-in-carrier (CnC, DoubleTalk «несущая в несущей») degradation model.

Data: Comtech CDM-760 datasheet (CnC Ratio −7…+7 dB interferer to desired, Δ0 at 0 dB, symbol rate
ratio up to 3:1 TX/RX or RX/TX, loop-back delay 0–300 ms, non-processing satellite, the station
receives its own carrier back) and CDM-625A datasheet (the +0.3 dB extra at +10 dB ratio, which
gives the 0.03 dB/dB slope for r > 0 adopted for CDM-760).
"""

CNC_BASE_DEGRADATION_DB: dict[str, float] = {
    "QPSK": 0.3,
    "8PSK": 0.3,
    "16APSK": 0.4,
    "32APSK": 0.5,
    "64APSK": 0.6,
    "128APSK": 0.7,
    "256APSK": 0.8,
}

CNC_SLOPE_DB_PER_DB = 0.03
CNC_MAX_LEVEL_RATIO_DB = 7.0
CNC_MAX_SYMBOL_RATE_RATIO = 3.0
CNC_MIN_DELAY_MS = 0.0
CNC_MAX_DELAY_MS = 300.0

_LIMIT_TOL = 1e-9


def cnc_base_degradation_db(modulation: str) -> float:
    """Δ0 of CDM-760 for the modulation, dB (at equal levels r = 0 dB). Raises ValueError outside the table."""
    value = CNC_BASE_DEGRADATION_DB.get(modulation.strip().upper())
    if value is None:
        raise ValueError(
            f"No CDM-760 CnC degradation for modulation '{modulation}': supported {sorted(CNC_BASE_DEGRADATION_DB)}"
        )
    return value


def cnc_degradation_db(modulation: str, level_ratio_db: float) -> float:
    """
    Required Es/N0 degradation Δ(r) = Δ0(modulation) + 0.03·max(0, r), dB.
    For r < 0 it is Δ0. The level ratio r = foreign level − own loop-back level at the demodulator input, dB.
    """
    return cnc_base_degradation_db(modulation) + CNC_SLOPE_DB_PER_DB * max(0.0, level_ratio_db)


def symbol_rate_ratio(own_symbol_rate_sps: float, other_symbol_rate_sps: float) -> float:
    """The larger symbol rate divided by the smaller (TX/RX or RX/TX, both directions ≤ 3:1)."""
    if own_symbol_rate_sps <= 0 or other_symbol_rate_sps <= 0:
        raise ValueError("Symbol rates must be positive")
    return max(own_symbol_rate_sps, other_symbol_rate_sps) / min(own_symbol_rate_sps, other_symbol_rate_sps)


def cnc_support_reasons(
    modulation: str,
    level_ratio_db: float,
    own_symbol_rate_sps: float,
    other_symbol_rate_sps: float,
    delay_ms: float,
) -> list[str]:
    """Reasons why CnC is not supported by the modem limits (empty list = supported)."""
    reasons: list[str] = []
    try:
        cnc_base_degradation_db(modulation)
    except ValueError:
        reasons.append(
            f"модуляция {modulation} вне таблицы CDM-760 ({', '.join(CNC_BASE_DEGRADATION_DB)})"
        )
    if abs(level_ratio_db) > CNC_MAX_LEVEL_RATIO_DB + _LIMIT_TOL:
        reasons.append(f"отношение уровней r = {level_ratio_db:+.2f} дБ вне ±{CNC_MAX_LEVEL_RATIO_DB:g} дБ")
    ratio = symbol_rate_ratio(own_symbol_rate_sps, other_symbol_rate_sps)
    if ratio > CNC_MAX_SYMBOL_RATE_RATIO + _LIMIT_TOL:
        reasons.append(f"отношение символьных скоростей {ratio:.2f}:1 больше {CNC_MAX_SYMBOL_RATE_RATIO:g}:1")
    if not CNC_MIN_DELAY_MS - _LIMIT_TOL <= delay_ms <= CNC_MAX_DELAY_MS + _LIMIT_TOL:
        reasons.append(f"задержка loop-back {delay_ms:.1f} мс вне {CNC_MIN_DELAY_MS:g}–{CNC_MAX_DELAY_MS:g} мс")
    return reasons
