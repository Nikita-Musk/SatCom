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
    output back-off, the amplifier type and the number of carriers. From its reports (series of 2026-10-14, AUTO IBO and
    C/IM): LTWTA with 4 carriers: OBO 1 / 3 / 5 dB → C/IM 10.60 / 16.25 / 22.57 dB; at OBO 3 dB and 4 carriers a TWTA gives
    14.55 dB and an SSPA 16.30 dB; one carrier in an LTWTA 19.19 dB against 16.25 dB for four: 4.9 dB per decade of the
    number of carriers. Between the OBO points it is linear, outside them the slope of the nearest segment goes on; the
    other types are assumed to have the shape of the LTWTA curve (only one OBO is known for them).
  * A lone carrier has no intermodulation of other carriers; SatMaster prints a finite C/IM even for one carrier, here
    it is not accounted for (the physics), unless the C/IM is given.

Which case applies when the number of carriers is not given: a carrier whose allocated band takes at least 90 % of
the transponder is alone in it (no intermodulation, all of the transponder power is its power); a narrower one shares
the transponder.
"""
import math

import numpy as np

# Несущая считается «на весь транспондер», если её выделенная полоса не меньше этой доли полосы транспондера;
# иначе в транспондере есть и другие несущие, и рабочую точку определяет интермодуляция
FULL_TRANSPONDER_SHARE = 0.9
# Рабочая точка по умолчанию для несущей, которая делит транспондер с другими: OBO 3 дБ, IBO — по характеристике усилителя
SHARED_TRANSPONDER_OBO_DB = 3.0
# Самая глубокая рабочая точка, которую подбор планирует по линии: верх типичного диапазона OBO 3–7 дБ у лампового усилителя
# при нескольких несущих (CPI: 3–7 дБ; satsig: OBO 3.5 при IBO 6). Если линии нужно меньше мощности, остаток остаётся
# у транспондера. Опыт владельца: сбалансированная одиночная несущая на всю полосу получилась при IBO ≈ 6.7 / OBO ≈ 4.8
PLANNED_OBO_CEILING_DB = 6.0

# C/IM транспондера при четырёх несущих, LTWTA: OBO (дБ) → C/IM (дБ). Отчёты SatMaster Pro 37–39 серии 2026-10-14
C_OVER_IM_LTWTA_4_CARRIERS: dict[float, float] = {1.0: 10.60, 3.0: 16.25, 5.0: 22.57}
# Другие усилители при OBO 3 дБ и четырёх несущих (отчёты 40, 41): сдвиг относительно LTWTA, форма кривой — как у LTWTA
C_OVER_IM_TYPE_OFFSET_DB: dict[str, float] = {"LTWTA": 0.0, "TWTA": 14.55 - 16.25, "SSPA": 16.30 - 16.25}
C_OVER_IM_REFERENCE_CARRIERS = 4
# Одна несущая против четырёх при OBO 3 дБ: 19.19 против 16.25 дБ (отчёт 42) — 4.88 дБ на декаду числа несущих
C_OVER_IM_PER_DECADE_OF_CARRIERS_DB = (19.19 - 16.25) / math.log10(C_OVER_IM_REFERENCE_CARRIERS)


def _ltwta_c_over_im_db(obo_db: float) -> float:
    """The LTWTA curve with four carriers: linear between the points, the slope of the nearest segment outside them."""
    xs = sorted(C_OVER_IM_LTWTA_4_CARRIERS)
    ys = [C_OVER_IM_LTWTA_4_CARRIERS[x] for x in xs]
    if obo_db < xs[0]:
        return ys[0] + (ys[1] - ys[0]) / (xs[1] - xs[0]) * (obo_db - xs[0])
    if obo_db > xs[-1]:
        return ys[-1] + (ys[-1] - ys[-2]) / (xs[-1] - xs[-2]) * (obo_db - xs[-1])
    return float(np.interp(obo_db, xs, ys))


def c_over_im_at_obo_db(obo_db: float, amplifier_type: str = "TWTA", carriers: int = C_OVER_IM_REFERENCE_CARRIERS) -> float:
    """
    C/IM of the transponder at the output back-off, for the amplifier type and the number of carriers it carries
    (SatMaster Pro's figures, see the module description).
    """
    amplifier_type = amplifier_type.upper()
    if amplifier_type not in C_OVER_IM_TYPE_OFFSET_DB:
        raise ValueError(f"Unknown amplifier type: '{amplifier_type}'. Supported: {list(C_OVER_IM_TYPE_OFFSET_DB)}")
    if carriers < 1:
        raise ValueError("carriers must be at least 1")
    more_carriers = C_OVER_IM_PER_DECADE_OF_CARRIERS_DB * math.log10(carriers / C_OVER_IM_REFERENCE_CARRIERS)
    return _ltwta_c_over_im_db(obo_db) + C_OVER_IM_TYPE_OFFSET_DB[amplifier_type] - more_carriers


def fills_transponder(allocated_bandwidth_hz: float, transponder_bandwidth_hz: float) -> bool:
    """Does the carrier take (nearly) the whole transponder, i.e. is it the only one in it?"""
    return allocated_bandwidth_hz >= FULL_TRANSPONDER_SHARE * transponder_bandwidth_hz
