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
  * Third-order intermodulation power grows as the cube of the drive, the carriers as its first power, so
    C/IM improves by 2 dB for every 1 dB of additional output back-off (the factor 2 of the usual
    "C/IM ≈ … + 2·OBO" rules of thumb, e.g. ITU-R SM.1446). This is the only relation used to move a C/IM
    from one operating point to another (valid from OBO of about 3 dB up; nearer to saturation the real slope is
    smaller, so the law is optimistic there).
  * The reference point of that relation is a typical multi-carrier TWTA: C/IM about 21 dB at an output back-off of
    3.5 dB (satsig.net link-budget notes: "for a typical multi-carrier transponder the input back-off will be 6 dB
    and the output back-off 3.5 dB, C/IM around 21 dB"; CPI TWTA application notes give an output back-off of about
    3 dB for two carriers). Transponders with linearisers do better, saturated ones worse (a SatMaster report of the
    user has 17.4 dB at 3 dB): when the operator's figure is known, enter the C/IM; this reference is used only without it.

The dependence of C/IM on the number of carriers is not modelled (no verified formula; counting the third-order
products of N equal tones is exact only for a cubic non-linearity and says nothing about AM/PM and cross-modulation).
Which case applies when the number of carriers is not given: a carrier whose allocated band takes at least 90 % of
the transponder is alone in it (no intermodulation, all of the transponder power is its power); a narrower one shares
the transponder.
"""
# Несущая считается «на весь транспондер», если её выделенная полоса не меньше этой доли полосы транспондера;
# иначе в транспондере есть и другие несущие, и рабочую точку определяет интермодуляция
FULL_TRANSPONDER_SHARE = 0.9
# Рабочая точка по умолчанию для несущей, которая делит транспондер с другими (IBO / OBO, дБ)
SHARED_TRANSPONDER_IBO_DB = 5.0
SHARED_TRANSPONDER_OBO_DB = 3.0
# Самая глубокая рабочая точка, которую подбор планирует по линии: верх типичного диапазона OBO 3–7 дБ у лампового усилителя
# при нескольких несущих (CPI: 3–7 дБ; satsig: OBO 3.5 при IBO 6). Если линии нужно меньше мощности, остаток остаётся
# у транспондера. Опыт владельца: сбалансированная одиночная несущая на всю полосу получилась при IBO ≈ 6.7 / OBO ≈ 4.8
PLANNED_OBO_CEILING_DB = 6.0
# Опорная точка закона третьего порядка для C/IM
TYPICAL_MULTI_CARRIER_OBO_DB = 3.5
TYPICAL_MULTI_CARRIER_C_OVER_IM_DB = 21.0
IM3_SLOPE_DB_PER_DB = 2.0


def c_over_im_at_obo_db(obo_db: float, reference_c_over_im_db: float = TYPICAL_MULTI_CARRIER_C_OVER_IM_DB,
                        reference_obo_db: float = TYPICAL_MULTI_CARRIER_OBO_DB) -> float:
    """C/IM at another output back-off, from a known point: +2 dB per dB of back-off (third-order products)."""
    return reference_c_over_im_db + IM3_SLOPE_DB_PER_DB * (obo_db - reference_obo_db)


def fills_transponder(allocated_bandwidth_hz: float, transponder_bandwidth_hz: float) -> bool:
    """Does the carrier take (nearly) the whole transponder, i.e. is it the only one in it?"""
    return allocated_bandwidth_hz >= FULL_TRANSPONDER_SHARE * transponder_bandwidth_hz
