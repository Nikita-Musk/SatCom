"""
A transponder shared by several carriers (FDMA / MCPC): the operating point is set by the bandwidth share and the
intermodulation, not by the modulation of one carrier.

What is physics and what is a typical value (the full logic: .claude/reference/transponder_operating_point.md):
  * The operating point without IBO/OBO from the user is the one of the methodology, as in SatMaster: a carrier sharing the
    transponder works at OBO 3 dB (SHARED_TRANSPONDER_OBO_DB) with the IBO from the amplifier curve, a lone carrier at the
    point its modulation allows (single_carrier.py). Fitting the point to the link (the carrier's share of the power equals
    its share of the bandwidth, PEB = BW) is opt-in (`balanced: true`), not deeper than OBO 6 dB (PLANNED_OBO_CEILING_DB).
  * Intermodulation of the transponder (the C/IM of the downlink): the figures of SatMaster Pro, which computes it from the
    input back-off and the amplifier type, and for an LTWTA the band (constants.py: C_OVER_IM_BY_IBO; the number of carriers acts only through the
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


def _interpolate(points: dict[float, float], x: float) -> float:
    """Linear between the points, outside them the slope of the nearest segment goes on."""
    xs = sorted(points)
    ys = [points[p] for p in xs]
    if x < xs[0]:
        return ys[0] + (ys[1] - ys[0]) / (xs[1] - xs[0]) * (x - xs[0])
    if x > xs[-1]:
        return ys[-1] + (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]) * (x - xs[-1])
    return float(np.interp(x, xs, ys))


def c_over_im_at_ibo_db(ibo_db: float, amplifier_type: str = "TWTA", band: str | None = None) -> float:
    """
    C/IM of the transponder at the input back-off for the amplifier type, as SatMaster Pro computes it (its AUTO value):
    the law `C_OVER_IM_BY_IBO`, the same in every band — except an LTWTA in the Ku band: there the C law at the input back-off
    times `KU_C_OVER_IM_IBO_SCALE`, corrected to the points SatMaster gives in Ku (`C_OVER_IM_KU_BY_IBO`).
    """
    amplifier_type = amplifier_type.upper()
    if amplifier_type not in C_OVER_IM_BY_IBO:
        raise ValueError(f"Unknown amplifier type: '{amplifier_type}'. Supported: {list(C_OVER_IM_BY_IBO)}")
    points = C_OVER_IM_BY_IBO[amplifier_type]
    measured = C_OVER_IM_KU_BY_IBO.get(amplifier_type) if band == "Ku" else None
    if not measured:
        return _interpolate(points, ibo_db)
    # у насыщения (IBO 0) поправки нет: там закон один для всех диапазонов, как у TWTA и SSPA
    marks = [0.0, *sorted(measured)]
    corrections = [0.0, *(measured[m] - _interpolate(points, m * KU_C_OVER_IM_IBO_SCALE) for m in marks[1:])]
    return _interpolate(points, ibo_db * KU_C_OVER_IM_IBO_SCALE) + float(np.interp(ibo_db, marks, corrections))


def fills_transponder(allocated_bandwidth_hz: float, transponder_bandwidth_hz: float) -> bool:
    """Does the carrier take (nearly) the whole transponder, i.e. is it the only one in it?"""
    return allocated_bandwidth_hz >= FULL_TRANSPONDER_SHARE * transponder_bandwidth_hz
