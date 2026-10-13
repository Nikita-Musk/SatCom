"""
Operating point of a satellite TWTA that carries ONE DVB-S2 carrier through the whole transponder.

Source: A. Bertella, V. Mignone, B. Sacco, M. Tabone, "DVB-S2 — the second generation standard for satellite
broadcasting and unicast", EBU Technical Review, January 2007 (lab tests on a TWTA, normal FECFRAME, no pilots,
27.5 Mbaud, roll-off 0.35; they confirm the simulations of ETSI TR 102 376, Table H.1). The optimum operating
point — the one that minimises the sum of the non-linear degradation and the output back-off — is:

    QPSK 1/2     IBO 0 dB   OBO 0.3 dB   degradation ≈ 0.5 dB
    8PSK         IBO 1 dB   OBO 0.4 dB   degradation ≈ 0.6 dB
    16APSK       IBO 4 dB   OBO 1.6 dB   degradation ≈ 3.0 dB
    32APSK       IBO 7 dB   OBO 3.2 dB   degradation ≈ 5.4 dB

QPSK and 8PSK have a nearly constant envelope and run close to saturation. 16APSK and 32APSK need more
back-off, or pre-distortion in the modulator, which lets them run closer to saturation (not covered here).
The practical rule for a carrier that takes the whole transponder is an output back-off of at least 1 dB:
QPSK and 8PSK are therefore run at OBO 1 dB (the measured optimum is closer to saturation), 16APSK and 32APSK at
their higher measured optimum.
With several carriers in the transponder the back-off is set by the intermodulation instead: enter the
input/output back-off and the C/IM of the transponder yourself.

The same four points give the input→output characteristic of that TWTA (piecewise linear; beyond the last
point the slope of the last segment is continued). For modulations the source does not cover (64/128/256APSK)
the input back-off is an engineering estimate (see app/calculations/dvbs2x.py) and the output back-off
follows from the characteristic above.
"""
from app.calculations.dvbs2x import DVBS2X_NEW_MODCODS, recommended_ibo_s2x_db

# (input back-off, output back-off) в дБ
SINGLE_CARRIER_TWTA_POINTS: dict[str, tuple[float, float]] = {
    "QPSK": (0.0, 0.3),
    "8PSK": (1.0, 0.4),
    "16APSK": (4.0, 1.6),
    "32APSK": (7.0, 3.2),
}
# Практическая нижняя граница OBO несущей на весь транспондер, дБ (запас от насыщения: ALC, стабильность)
MIN_OPERATING_OBO_DB = 1.0
_SAME_AS = {"8APSK": "8PSK"}  # 8APSK-L (DVB-S2X) — почти постоянная огибающая, как 8PSK


def single_carrier_twta_obo_db(ibo_db: float) -> float:
    """Output back-off of the reference TWTA at the given input back-off."""
    points = sorted(SINGLE_CARRIER_TWTA_POINTS.values())
    if ibo_db <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        if ibo_db <= x1:
            return y0 + (y1 - y0) * (ibo_db - x0) / (x1 - x0)
    (x0, y0), (x1, y1) = points[-2], points[-1]
    return y1 + (y1 - y0) / (x1 - x0) * (ibo_db - x1)


def single_carrier_twta_ibo_db(obo_db: float) -> float:
    """Input back-off of the reference TWTA that gives the output back-off (inverse of the characteristic)."""
    points = sorted(SINGLE_CARRIER_TWTA_POINTS.values())
    if obo_db <= points[0][1]:
        return points[0][0]
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        if obo_db <= y1:
            return x0 + (x1 - x0) * (obo_db - y0) / (y1 - y0)
    (x0, y0), (x1, y1) = points[-2], points[-1]
    return x1 + (x1 - x0) / (y1 - y0) * (obo_db - y1)


def single_carrier_twta_point(modulation: str, fec_rate: str) -> tuple[float, float] | None:
    """(IBO, OBO) of a single carrier through a TWTA, or None if the modulation is not known here."""
    family = _SAME_AS.get(modulation, modulation)
    if family in SINGLE_CARRIER_TWTA_POINTS:
        ibo, obo = SINGLE_CARRIER_TWTA_POINTS[family]
    elif (modulation, fec_rate) in DVBS2X_NEW_MODCODS:  # 64/128/256APSK: оценка IBO
        ibo = recommended_ibo_s2x_db(modulation, fec_rate)
        obo = single_carrier_twta_obo_db(ibo)
    else:
        return None
    return _apply_floor(ibo, obo)


def single_carrier_twta_raw_obo_db(modulation: str, fec_rate: str) -> float | None:
    """Measured (or, for 64/128/256APSK, estimated) output back-off of a single carrier, without the 1 dB floor."""
    family = _SAME_AS.get(modulation, modulation)
    if family in SINGLE_CARRIER_TWTA_POINTS:
        return SINGLE_CARRIER_TWTA_POINTS[family][1]
    if (modulation, fec_rate) in DVBS2X_NEW_MODCODS:
        return single_carrier_twta_obo_db(recommended_ibo_s2x_db(modulation, fec_rate))
    return None


def _apply_floor(ibo: float, obo: float) -> tuple[float, float]:
    if obo < MIN_OPERATING_OBO_DB:
        # Оптимум замера лежит у самого насыщения; на практике несущую на весь транспондер держат не ближе 1 дБ
        return single_carrier_twta_ibo_db(MIN_OPERATING_OBO_DB), MIN_OPERATING_OBO_DB
    return ibo, obo
