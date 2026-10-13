"""
A transponder shared by several carriers (FDMA / MCPC): the back-off is set by intermodulation, not by the
modulation of one carrier.

What is physics and what is a typical value:
  * Third-order intermodulation power grows as the cube of the drive, the carriers as its first power, so
    C/IM improves by 2 dB for every 1 dB of additional output back-off (the factor 2 of the usual
    "C/IM ≈ … + 2·OBO" rules of thumb, e.g. ITU-R SM.1446). This is the only relation used to move a C/IM
    from one operating point to another.
  * Typical operating point of a multi-carrier TWTA: input back-off 6 dB, output back-off 3.5 dB, C/IM about
    21 dB (satsig.net link-budget notes: "for a typical multi-carrier transponder the input back-off will be 6 dB
    and the output back-off 3.5 dB, C/IM around 21 dB"; CPI TWTA application notes give an output back-off of
    about 3 dB for two carriers). Transponders with linearisers do better, saturated ones worse: when the
    operator's figures are known, enter the back-off and the C/IM; these defaults are used only without them.
Which case applies when the number of carriers is not given: a carrier whose allocated band takes at least 90 %
of the transponder is alone in it (a single carrier at the operating point of single_carrier.py); a narrower
one shares the transponder with others, and the multi-carrier point above is used.
The dependence of C/IM on the number of carriers is not modelled (no verified formula): the typical point is
taken as it is for any number of carriers above one.
"""
# Несущая считается «на весь транспондер», если её выделенная полоса не меньше этой доли полосы транспондера;
# иначе в транспондере есть и другие несущие, и рабочую точку определяет интермодуляция
FULL_TRANSPONDER_SHARE = 0.9
TYPICAL_MULTI_CARRIER_IBO_DB = 6.0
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
