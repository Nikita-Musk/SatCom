import math
from ..validation.validators import validate_positive_finite, validate_finite, validate_range
from .dvbs2 import DVBS2_MODCODS, ModCodSpec


def get_modcod(modulation: str, fec_rate: str) -> ModCodSpec:
    """
    Get DVB-S2 ModCod parameters (ETSI EN 302 307-1, Table 13).

    Args:
        modulation: Modulation type (e.g. "QPSK").
        fec_rate: FEC code rate (e.g. "3/4").

    Raises:
        ValueError: If the modulation/FEC combination is not defined in DVB-S2.
    """
    key = (modulation, fec_rate)
    if key not in DVBS2_MODCODS:
        raise ValueError(
            f"Unknown modulation/FEC combination: {modulation} with FEC {fec_rate}. "
            f"Supported combinations: {list(DVBS2_MODCODS.keys())}"
        )
    return DVBS2_MODCODS[key]


def get_required_es_n0_db(modulation: str, fec_rate: str) -> float:
    """
    Get ideal required Es/N0 in dB for given ModCod (QEF, AWGN, normal FECFRAME).

    Returns:
        Required Es/N0 in dB.
    """
    return get_modcod(modulation, fec_rate).ideal_es_n0_db


def get_required_eb_n0_db(modulation: str, fec_rate: str) -> float:
    """
    Get ideal required Eb/N0 in dB for given ModCod.

    Eb/N0 = Es/N0 - 10*log10(spectral efficiency)   (ETSI EN 302 307-1, Table 13 note)

    Returns:
        Required Eb/N0 in dB.
    """
    modcod = get_modcod(modulation, fec_rate)
    return modcod.ideal_es_n0_db - 10 * math.log10(modcod.spectral_efficiency)


def calculate_symbol_rate_sps(
    bandwidth_hz: float,
    roll_off_factor: float = 0.20,
) -> float:
    """
    Calculate symbol rate from occupied bandwidth.

    Formula:
        Rs = BW / (1 + α)

    Args:
        bandwidth_hz: Occupied signal bandwidth in Hz. Must be > 0.
        roll_off_factor: Roll-off factor α. Must be in [0.05, 0.35].

    Returns:
        Symbol rate in symbols per second.
    """
    validate_positive_finite(bandwidth_hz=bandwidth_hz)
    validate_range(roll_off_factor, 0.05, 0.35, "roll_off_factor")
    return bandwidth_hz / (1 + roll_off_factor)


def calculate_bit_rate_bps(
    bandwidth_hz: float,
    modulation: str,
    fec_rate: str,
    roll_off_factor: float = 0.20,
) -> float:
    """
    Calculate useful bit rate (bps) for a DVB-S2 ModCod.

    Formula:
        BitRate = Rs * η,  Rs = BW / (1 + α)

    where η is the spectral efficiency of the ModCod (information bits per
    symbol, ETSI EN 302 307-1 Table 13), which already accounts for LDPC/BCH
    overhead. Pilots and PL header overhead are not included.

    Args:
        bandwidth_hz: Occupied signal bandwidth in Hz. Must be > 0.
        modulation: Modulation type (QPSK, 8PSK, 16APSK, 32APSK).
        fec_rate: FEC code rate (1/4 ... 9/10).
        roll_off_factor: Roll-off factor α. Must be in [0.05, 0.35].

    Returns:
        Bit rate in bps.
    """
    modcod = get_modcod(modulation, fec_rate)
    symbol_rate = calculate_symbol_rate_sps(bandwidth_hz, roll_off_factor)
    return symbol_rate * modcod.spectral_efficiency


def calculate_link_margin_db(
    eb_n0_db: float,
    required_eb_n0_db: float,
    implementation_margin_db: float,
) -> float:
    """
    Calculate link margin in dB.

    Args:
        eb_n0_db: Actual Eb/N0 in dB. Can be negative.
        required_eb_n0_db: Required Eb/N0 in dB. Can be negative.
        implementation_margin_db: Implementation margin in dB.

    Returns:
        Link margin in dB.
    """
    validate_finite(eb_n0_db=eb_n0_db, required_eb_n0_db=required_eb_n0_db, implementation_margin_db=implementation_margin_db)

    return (
        eb_n0_db
        - required_eb_n0_db
        - implementation_margin_db)


def calculate_eb_n0(
    cn0_dbhz: float,
    bit_rate_bps: float,
) -> float:
    """
    Calculate Eb/N0 from C/N0 and bit rate.

    Args:
        cn0_dbhz: Carrier to noise density ratio in dBHz.
        bit_rate_bps: Bit rate in bps. Must be > 0.

    Returns:
        Eb/N0 in dB.
    """
    validate_finite(cn0_dbhz=cn0_dbhz)
    validate_positive_finite(bit_rate_bps=bit_rate_bps)
    return cn0_dbhz - 10 * math.log10(bit_rate_bps)
