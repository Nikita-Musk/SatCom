"""
A transponder shared by several carriers (FDMA / MCPC): the operating point is set by the bandwidth share and the
intermodulation, not by the modulation of one carrier.

What is physics and what is a typical value (the full logic: .claude/reference/transponder_operating_point.md):
  * The operating point of the transponder is not a constant. Without IBO/OBO from the user it follows the link: the
    carrier's share of the transponder power equals its share of the bandwidth (a balanced link, PEB = BW; a lone
    carrier owns all the power), so that neither power nor bandwidth is wasted; within two limits:
    not deeper than OBO 6 dB (PLANNED_OBO_CEILING_DB, the upper end of the typical range of a multi-carrier TWTA: a
    link that needs less power leaves the rest to the transponder) and not closer to saturation than the modulation
    allows (single_carrier.py). The fixed pair IBO 5 dB / OBO 3 dB is available as `balanced: false`.
  * Intermodulation of the transponder (the C/IM of the downlink): the figures of SatMaster Pro, which computes it from the
    input back-off and the amplifier type (constants.py: C_OVER_IM_BY_IBO; the number of carriers acts only through the
    IBO that goes with the output back-off). It is applied to a lone carrier too: for it it stands for the distortion of
    the carrier by its own modulation, as SatMaster does; type the C/IM to replace it.

Which case applies when the number of carriers is not given: a carrier whose allocated band takes at least 90 % of
the transponder is alone in it (all of the transponder power is its power); a narrower one shares the transponder.
"""
import numpy as np

from app.calculations.constants import C_OVER_IM_BY_IBO, C_OVER_IM_KU_BY_IBO, KU_C_OVER_IM_IBO_SCALE

# Несущая считается «на весь транспондер», если её выделенная полоса не меньше этой доли полосы транспондера;
# иначе в транспондере есть и другие несущие, и рабочую точку определяет интермодуляция
FULL_TRANSPONDER_SHARE = 0.9
# Рабочая точка по умолчанию для несущей, которая делит транспондер с другими: OBO 3 дБ, IBO — по характеристике усилителя
SHARED_TRANSPONDER_OBO_DB = 3.0
# Самая глубокая рабочая точка, которую подбор планирует по линии: верх типичного диапазона OBO 3–7 дБ у лампового усилителя
# при нескольких несущих (CPI: 3–7 дБ; satsig: OBO 3.5 при IBO 6). Если линии нужно меньше мощности, остаток остаётся
# у транспондера. Опыт владельца: сбалансированная одиночная несущая на всю полосу получилась при IBO ≈ 6.7 / OBO ≈ 4.8
PLANNED_OBO_CEILING_DB = 6.0


def _c_over_im_points(amplifier_type: str, band: str | None) -> dict[float, float]:
    """The points of the law: C band as measured; Ku band — the measured Ku points, elsewhere the C law at IBO × scale."""
    points = C_OVER_IM_BY_IBO[amplifier_type]
    if band != "Ku":
        return points
    measured = C_OVER_IM_KU_BY_IBO.get(amplifier_type, {})
    scaled = {ibo / KU_C_OVER_IM_IBO_SCALE: value for ibo, value in points.items()}
    # точка, снятая в Ku, вытесняет пересчитанные рядом с ней (ближе 0.25 дБ по IBO), чтобы кривая не ломалась
    kept = {ibo: value for ibo, value in scaled.items() if all(abs(ibo - m) >= 0.25 for m in measured)}
    return kept | measured


def c_over_im_at_ibo_db(ibo_db: float, amplifier_type: str = "TWTA", band: str | None = None) -> float:
    """
    C/IM of the transponder at the input back-off for the amplifier type, as SatMaster Pro computes it (its AUTO value):
    the C-band law `C_OVER_IM_BY_IBO`; in the Ku band the points SatMaster gives there (`C_OVER_IM_KU_BY_IBO`), elsewhere the C law
    at the input back-off times `KU_C_OVER_IM_IBO_SCALE`. Linear between the points, outside them the slope of the nearest
    segment goes on. Any other band (or none) takes the C law.
    """
    amplifier_type = amplifier_type.upper()
    if amplifier_type not in C_OVER_IM_BY_IBO:
        raise ValueError(f"Unknown amplifier type: '{amplifier_type}'. Supported: {list(C_OVER_IM_BY_IBO)}")
    points = _c_over_im_points(amplifier_type, band)
    xs = sorted(points)
    ys = [points[x] for x in xs]
    if ibo_db < xs[0]:
        return ys[0] + (ys[1] - ys[0]) / (xs[1] - xs[0]) * (ibo_db - xs[0])
    if ibo_db > xs[-1]:
        return ys[-1] + (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]) * (ibo_db - xs[-1])
    return float(np.interp(ibo_db, xs, ys))


def fills_transponder(allocated_bandwidth_hz: float, transponder_bandwidth_hz: float) -> bool:
    """Does the carrier take (nearly) the whole transponder, i.e. is it the only one in it?"""
    return allocated_bandwidth_hz >= FULL_TRANSPONDER_SHARE * transponder_bandwidth_hz
