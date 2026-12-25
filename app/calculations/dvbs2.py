"""
DVB-S2 ModCod table (normal FECFRAME, 64 800 bits, no pilots).

Source: ETSI EN 302 307-1 V1.4.1 (2014-11), Table 13 — ideal Es/N0 at
Quasi Error Free (PER = 1e-7) over AWGN, and spectral efficiency per unit
symbol rate. Values are ideal: real modems add implementation loss, and short
FECFRAMEs need an extra 0.2–0.3 dB.
"""
from typing import NamedTuple


class ModCodSpec(NamedTuple):
    bits_per_symbol: int
    spectral_efficiency: float  # информационных бит на символ (без пилотов)
    ideal_es_n0_db: float       # требуемый Es/N0 при QEF, дБ


DVBS2_MODCODS: dict[tuple[str, str], ModCodSpec] = {
    ("QPSK", "1/4"): ModCodSpec(2, 0.490243, -2.35),
    ("QPSK", "1/3"): ModCodSpec(2, 0.656448, -1.24),
    ("QPSK", "2/5"): ModCodSpec(2, 0.789412, -0.3),
    ("QPSK", "1/2"): ModCodSpec(2, 0.988858, 1.0),
    ("QPSK", "3/5"): ModCodSpec(2, 1.188304, 2.23),
    ("QPSK", "2/3"): ModCodSpec(2, 1.322253, 3.1),
    ("QPSK", "3/4"): ModCodSpec(2, 1.487473, 4.03),
    ("QPSK", "4/5"): ModCodSpec(2, 1.587196, 4.68),
    ("QPSK", "5/6"): ModCodSpec(2, 1.654663, 5.18),
    ("QPSK", "8/9"): ModCodSpec(2, 1.766451, 6.2),
    ("QPSK", "9/10"): ModCodSpec(2, 1.788612, 6.42),
    ("8PSK", "3/5"): ModCodSpec(3, 1.779991, 5.5),
    ("8PSK", "2/3"): ModCodSpec(3, 1.980636, 6.62),
    ("8PSK", "3/4"): ModCodSpec(3, 2.228124, 7.91),
    ("8PSK", "5/6"): ModCodSpec(3, 2.478562, 9.35),
    ("8PSK", "8/9"): ModCodSpec(3, 2.646012, 10.69),
    ("8PSK", "9/10"): ModCodSpec(3, 2.679207, 10.98),
    ("16APSK", "2/3"): ModCodSpec(4, 2.637201, 8.97),
    ("16APSK", "3/4"): ModCodSpec(4, 2.966728, 10.21),
    ("16APSK", "4/5"): ModCodSpec(4, 3.165623, 11.03),
    ("16APSK", "5/6"): ModCodSpec(4, 3.300184, 11.61),
    ("16APSK", "8/9"): ModCodSpec(4, 3.523143, 12.89),
    ("16APSK", "9/10"): ModCodSpec(4, 3.567342, 13.13),
    ("32APSK", "3/4"): ModCodSpec(5, 3.703295, 12.73),
    ("32APSK", "4/5"): ModCodSpec(5, 3.951571, 13.64),
    ("32APSK", "5/6"): ModCodSpec(5, 4.11954, 14.28),
    ("32APSK", "8/9"): ModCodSpec(5, 4.397854, 15.69),
    ("32APSK", "9/10"): ModCodSpec(5, 4.453027, 16.05),
}
