"""
DVB-S2X ModCods (normal FECFRAME, 64 800 bits, no pilots, linear AWGN channel).

Source: ETSI EN 302 307-2 V1.4.1 (2024-08), Table 20a — the ModCods that S2X adds to DVB-S2, with the
ideal Es/N0 at quasi-error-free FER = 1e-5, the spectral efficiency per unit symbol rate, and the
Csat/(N0·Rs) of a single carrier through a hard limiter (a saturated, non-linear channel). The
"-L" codes (low-rate, linear-channel optimised) are written as part of the FEC rate: "16APSK 3/5-L".

The DVB-S2X catalogue is a superset: the 28 ModCods of DVB-S2 (ETSI EN 302 307-1, Table 13) stay valid
with their values, and S2X also allows the roll-offs 0.15, 0.10 and 0.05 besides 0.35, 0.25 and 0.20.
Frame structure (EN 302 307-1/-2): PLHEADER 90 symbols; pilots 36 symbols every 16 slots of 90.
Values are ideal: real modems add implementation loss, and short FECFRAMEs need extra Es/N0.
"""
import math
from typing import NamedTuple

from app.calculations.dvbs2 import DVBS2_MODCODS

DVBS2_ROLL_OFFS = (0.35, 0.25, 0.20)
DVBS2X_ROLL_OFFS = (0.35, 0.25, 0.20, 0.15, 0.10, 0.05)

PLHEADER_SYMBOLS = 90
SLOT_SYMBOLS = 90
PILOT_BLOCK_SYMBOLS = 36
PILOT_BLOCK_EVERY_SLOTS = 16
NORMAL_FECFRAME_BITS = 64_800


class S2xModCodSpec(NamedTuple):
    bits_per_symbol: int
    spectral_efficiency: float  # информационных бит на символ (без пилотов и PLHEADER)
    ideal_es_n0_db: float  # при QEF (FER 1e-5), линейный канал с белым шумом
    csat_hard_limiter_db: float  # Csat/(N0·Rs) одной несущей через жёсткий ограничитель


DVBS2X_NEW_MODCODS: dict[tuple[str, str], S2xModCodSpec] = {
    ("QPSK", "2/9"): S2xModCodSpec(2, 0.434841, -2.85, -2.45),
    ("QPSK", "13/45"): S2xModCodSpec(2, 0.567805, -2.03, -1.6),
    ("QPSK", "9/20"): S2xModCodSpec(2, 0.889135, 0.22, 0.69),
    ("QPSK", "11/20"): S2xModCodSpec(2, 1.088581, 1.45, 1.97),
    ("8APSK", "5/9-L"): S2xModCodSpec(3, 1.647211, 4.73, 5.95),
    ("8APSK", "26/45-L"): S2xModCodSpec(3, 1.713601, 5.13, 6.35),
    ("8PSK", "23/36"): S2xModCodSpec(3, 1.896173, 6.12, 6.96),
    ("8PSK", "25/36"): S2xModCodSpec(3, 2.062148, 7.02, 7.93),
    ("8PSK", "13/18"): S2xModCodSpec(3, 2.145136, 7.49, 8.42),
    ("16APSK", "1/2-L"): S2xModCodSpec(4, 1.972253, 5.97, 8.4),
    ("16APSK", "8/15-L"): S2xModCodSpec(4, 2.10485, 6.55, 9.0),
    ("16APSK", "5/9-L"): S2xModCodSpec(4, 2.193247, 6.84, 9.35),
    ("16APSK", "26/45"): S2xModCodSpec(4, 2.281645, 7.51, 9.17),
    ("16APSK", "3/5"): S2xModCodSpec(4, 2.370043, 7.8, 9.38),
    ("16APSK", "3/5-L"): S2xModCodSpec(4, 2.370043, 7.41, 9.94),
    ("16APSK", "28/45"): S2xModCodSpec(4, 2.458441, 8.1, 9.76),
    ("16APSK", "23/36"): S2xModCodSpec(4, 2.524739, 8.38, 10.04),
    ("16APSK", "2/3-L"): S2xModCodSpec(4, 2.635236, 8.43, 11.06),
    ("16APSK", "25/36"): S2xModCodSpec(4, 2.745734, 9.27, 11.04),
    ("16APSK", "13/18"): S2xModCodSpec(4, 2.856231, 9.71, 11.52),
    ("16APSK", "7/9"): S2xModCodSpec(4, 3.077225, 10.65, 12.5),
    ("16APSK", "77/90"): S2xModCodSpec(4, 3.386618, 11.99, 14.0),
    ("32APSK", "2/3-L"): S2xModCodSpec(5, 3.291954, 11.1, 13.81),
    ("32APSK", "32/45"): S2xModCodSpec(5, 3.510192, 11.75, 14.5),
    ("32APSK", "11/15"): S2xModCodSpec(5, 3.620536, 12.17, 14.91),
    ("32APSK", "7/9"): S2xModCodSpec(5, 3.841226, 13.05, 15.84),
    ("64APSK", "32/45-L"): S2xModCodSpec(6, 4.206428, 13.98, 17.7),
    ("64APSK", "11/15"): S2xModCodSpec(6, 4.338659, 14.81, 17.97),
    ("64APSK", "7/9"): S2xModCodSpec(6, 4.603122, 15.47, 19.1),
    ("64APSK", "4/5"): S2xModCodSpec(6, 4.735354, 15.87, 19.54),
    ("64APSK", "5/6"): S2xModCodSpec(6, 4.936639, 16.55, 20.44),
    ("128APSK", "3/4"): S2xModCodSpec(7, 5.163248, 17.73, 21.43),
    ("128APSK", "7/9"): S2xModCodSpec(7, 5.355556, 18.53, 22.21),
    ("256APSK", "29/45-L"): S2xModCodSpec(8, 5.06569, 16.98, 21.6),
    ("256APSK", "2/3-L"): S2xModCodSpec(8, 5.241514, 17.24, 21.89),
    ("256APSK", "31/45-L"): S2xModCodSpec(8, 5.417338, 18.1, 22.9),
    ("256APSK", "32/45"): S2xModCodSpec(8, 5.593162, 18.59, 22.91),
    ("256APSK", "11/15-L"): S2xModCodSpec(8, 5.768987, 18.84, 23.8),
    ("256APSK", "3/4"): S2xModCodSpec(8, 5.900855, 19.57, 24.02),
}


def plframe_efficiency(bits_per_symbol: int, pilots: bool, fecframe_bits: int = NORMAL_FECFRAME_BITS) -> float | None:
    """
    Share of the symbols of a PLFRAME that carry the XFECFRAME (the rest is PLHEADER and pilots):
    S slots of 90 symbols are followed by the 90-symbol header; with pilots, 36 pilot symbols come
    after every 16 slots:  η_PL = 90·S / [90·(S+1) + 36·int((S−1)/16)]  (the pilot term only with pilots).
    """
    if bits_per_symbol < 1:
        raise ValueError(f"bits_per_symbol must be positive, got {bits_per_symbol}")
    slots = fecframe_bits / bits_per_symbol / SLOT_SYMBOLS
    if slots != int(slots):
        return None  # не целое число слотов (128APSK): кадровая структура S2X для него здесь не воспроизводится
    s = int(slots)
    pilot_symbols = PILOT_BLOCK_SYMBOLS * ((s - 1) // PILOT_BLOCK_EVERY_SLOTS) if pilots else 0
    return SLOT_SYMBOLS * s / (SLOT_SYMBOLS * (s + 1) + pilot_symbols)


def _all_modcods() -> dict[tuple[str, str], S2xModCodSpec]:
    """DVB-S2 ModCods (without hard-limiter data) followed by the ones S2X adds."""
    combined: dict[tuple[str, str], S2xModCodSpec] = {}
    for key, spec in DVBS2_MODCODS.items():
        combined[key] = S2xModCodSpec(spec.bits_per_symbol, spec.spectral_efficiency, spec.ideal_es_n0_db, math.nan)
    combined.update(DVBS2X_NEW_MODCODS)
    return combined


DVBS2X_MODCODS: dict[tuple[str, str], S2xModCodSpec] = _all_modcods()

# Рекомендованный input back-off для ModCod, которых нет в таблице DVB-S2: интерполяция по спектральной
# эффективности внутри семейства модуляции (за краями — крайнее значение). Для 8PSK/8APSK, 16APSK, 32APSK
# опорные точки берутся из таблицы DVB-S2 (RECOMMENDED_IBO_DB). Для 64/128/256APSK таблицы нет ни в стандарте,
# ни в общедоступных источниках: опорные точки — инженерная оценка по тенденции семейств (около +1.5–2 дБ на
# каждое удвоение числа точек), и они помечены как оценка; при реальных данных усилителя задавайте IBO/OBO.
_ESTIMATED_IBO_ANCHORS: dict[str, tuple[tuple[float, float], ...]] = {
    "64APSK": ((4.2, 9.0), (4.94, 10.5)),
    "128APSK": ((5.16, 10.5), (5.36, 11.0)),
    "256APSK": ((5.07, 11.0), (5.90, 12.5)),
}
_IBO_FAMILY = {"QPSK": "QPSK", "8PSK": "8PSK", "8APSK": "8PSK", "16APSK": "16APSK", "32APSK": "32APSK"}


def _ibo_anchors(modulation: str) -> tuple[tuple[float, float], ...]:
    from app.calculations.constants import RECOMMENDED_IBO_DB  # импорт внутри: constants не должен зависеть от этого модуля

    if modulation in _ESTIMATED_IBO_ANCHORS:
        return _ESTIMATED_IBO_ANCHORS[modulation]
    family = _IBO_FAMILY[modulation]
    points = sorted(
        (DVBS2_MODCODS[key].spectral_efficiency, ibo) for key, ibo in RECOMMENDED_IBO_DB.items() if key[0] == family
    )
    return tuple(points)


def recommended_ibo_s2x_db(modulation: str, fec_rate: str) -> float:
    """Recommended input back-off of a DVB-S2X ModCod (see the note above on the 64/128/256APSK estimates)."""
    try:
        spec = DVBS2X_NEW_MODCODS[(modulation, fec_rate)]
    except KeyError:
        raise ValueError(f"Unknown DVB-S2X ModCod: {modulation} {fec_rate}") from None
    anchors = _ibo_anchors(modulation)
    eta = spec.spectral_efficiency
    if eta <= anchors[0][0]:
        return anchors[0][1]
    if eta >= anchors[-1][0]:
        return anchors[-1][1]
    for (x0, y0), (x1, y1) in zip(anchors, anchors[1:], strict=False):
        if x0 <= eta <= x1:
            return y0 + (y1 - y0) * (eta - x0) / (x1 - x0)
    return anchors[-1][1]  # недостижимо: eta лежит между крайними опорными точками
