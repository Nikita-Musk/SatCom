import math
from dataclasses import dataclass

import numpy as np

from app.validation.validators import (
    validate_positive_finite,
    validate_non_negative,
)
from app.calculations.dvbs2x import DVBS2X_NEW_MODCODS, recommended_ibo_s2x_db
from app.calculations.constants import (
    RECOMMENDED_IBO_DB,
    LTWTA_IBO_OBO,
    LTWTA_SINGLE_CARRIER_IBO_OBO,
    TWTA_IBO_OBO,
    TWTA_SINGLE_CARRIER_IBO_OBO,
    SSPA_IBO_OBO
)


@dataclass(frozen=True)
class BucResult:
    """Result of BUC power calculation"""
    rated_power_w: float        # номинальная мощность BUC (Вт)
    rated_power_dbw: float      # номинальная мощность (дБВт)
    ibo_db: float               # Input Back-Off (дБ)
    actual_power_w: float       # реальная мощность после IBO (Вт)
    actual_power_dbw: float     # реальная мощность (дБВт)
    obo_db: float               # Output Back-Off (дБ)
    amplifier_type: str         # TWTA / LTWTA / SSPA

@dataclass(frozen=True)
class TxFeedResult:
    """Result of TX feedline loss calculation."""
    waveguide_loss_db: float
    connector_loss_db: float
    branching_loss_db: float
    total_loss_db: float

@dataclass(frozen=True)
class TxChainResult:
    """Full TX chain result."""
    buc: BucResult
    feed: TxFeedResult
    pointing_loss_db: float
    polarization_loss_db: float
    antenna_gain_dbi: float
    total_tx_losses_db: float   # feed + pointing + polarization
    eirp_dbw: float


def get_recommended_ibo(modulation: str, fec_rate: str) -> float:
    """
    Get recommended IBO for given ModCod from DVB-S2 table.

    IBO depends on modulation order:
    - QPSK:   0.0–2.0 dB (low sensitivity to nonlinearity)
    - 8PSK:   2.5–5.0 dB (moderate sensitivity)
    - 16APSK: 5.0–8.0 dB (high sensitivity)
    - 32APSK: 7.0–9.5 dB (maximum sensitivity)

    Higher modulation order requires more back-off to keep
    the amplifier in linear region and avoid constellation distortion.

    Args:
        modulation: Modulation type (QPSK, 8PSK, 16APSK, 32APSK).
        fec_rate: FEC code rate (1/4, 1/3, ..., 9/10).

    Returns:
        Recommended IBO in dB.
    """
    key = (modulation, fec_rate)
    if key in RECOMMENDED_IBO_DB:
        return RECOMMENDED_IBO_DB[key]
    if key in DVBS2X_NEW_MODCODS:
        return recommended_ibo_s2x_db(modulation, fec_rate)
    raise ValueError(
        f"Unknown ModCod: {modulation} {fec_rate}. "
        f"Available: {list(RECOMMENDED_IBO_DB.keys()) + list(DVBS2X_NEW_MODCODS.keys())}"
    )

def _interpolate_ibo_obo(ibo_db: float, table: dict[float, float]) -> float:
    """
    Linearly interpolate OBO from IBO using amplifier characteristic table.

    Args:
        ibo_db: Input Back-Off in dB.
        table: IBO→OBO lookup table for specific amplifier type.

    Returns:
        Output Back-Off in dB.
    """
    keys = sorted(table)
    if ibo_db > keys[-1]:
        # Глубже таблицы усилитель работает в линейной области: OBO растёт на столько же, на сколько IBO (потеря на сжатии постоянна)
        return table[keys[-1]] + (ibo_db - keys[-1])
    return float(np.interp(ibo_db, keys, [table[k] for k in keys]))

def _characteristic(amplifier_type: str, single_carrier: bool) -> dict[float, float]:
    """
    IBO → OBO table of the amplifier. One carrier compresses harder than several: for a TWTA the one-carrier
    characteristic is the measured one (EBU 2007), for an LTWTA the same shape through the SatMaster point; with several
    carriers each type has its own table; SSPA has one.
    """
    amplifier_type = amplifier_type.upper()
    tables = {"TWTA": TWTA_IBO_OBO, "LTWTA": LTWTA_IBO_OBO, "SSPA": SSPA_IBO_OBO}
    if amplifier_type not in tables:
        raise ValueError(f"Unknown amplifier type: '{amplifier_type}'. Supported: {list(tables)}")
    if single_carrier and amplifier_type == "TWTA":
        return TWTA_SINGLE_CARRIER_IBO_OBO
    if single_carrier and amplifier_type == "LTWTA":
        return LTWTA_SINGLE_CARRIER_IBO_OBO
    return tables[amplifier_type]


def calculate_obo_from_ibo(
    ibo_db: float,
    amplifier_type: str = "TWTA",
    single_carrier: bool = False,
) -> float:
    """
    Calculate Output Back-Off (OBO) from Input Back-Off (IBO).

    TWTA has nonlinear IBO→OBO characteristic due to AM/AM compression.
    SSPA is more linear — less compression for the same IBO.

    The difference (IBO - OBO) = compression loss, larger for a TWTA than for an SSPA and larger for one carrier than
    for several (see `_characteristic`); at IBO = 7 dB it is 3.8 dB for one carrier through a TWTA (EBU 2007).

    Args:
        ibo_db: Input Back-Off in dB. Must be >= 0.
                0 dB = saturation (maximum power, maximum distortion).
        amplifier_type: Amplifier type. "TWTA", "LTWTA" or "SSPA".
        single_carrier: One carrier in the amplifier: the measured one-carrier characteristic (TWTA, LTWTA).

    Returns:
        Output Back-Off in dB.
    """
    validate_non_negative(ibo_db=ibo_db)
    return _interpolate_ibo_obo(ibo_db, _characteristic(amplifier_type, single_carrier))


def calculate_ibo_from_obo(
    obo_db: float,
    amplifier_type: str = "TWTA",
    single_carrier: bool = False,
) -> float:
    """
    Input back-off that goes with a given output back-off (inverse of the IBO→OBO characteristic).

    Args:
        obo_db: Output back-off in dB. Must lie within the characteristic (0 … its last point).
        amplifier_type: "TWTA", "LTWTA" or "SSPA".
        single_carrier: One carrier in the amplifier (see `calculate_obo_from_ibo`).

    Returns:
        Input back-off in dB.
    """
    validate_non_negative(obo_db=obo_db)
    table = _characteristic(amplifier_type, single_carrier)
    ibos = sorted(table)
    obos = [table[i] for i in ibos]
    if obo_db > obos[-1]:
        return ibos[-1] + (obo_db - obos[-1])  # линейная область, как в calculate_obo_from_ibo
    return float(np.interp(obo_db, obos, ibos))


def calculate_buc_power(
    rated_power_w: float,
    modulation: str,
    fec_rate: str,
    amplifier_type: str = "TWTA",
    manual_ibo_db: float | None = None,
) -> BucResult:
    """
    Calculate BUC actual output power with back-off for given ModCod.

    IBO is either taken from DVB-S2 recommendation table
    or set manually if manual_ibo_db is provided.

    Args:
        rated_power_w: BUC rated (saturation) output power in Watts. Must be > 0.
        modulation: Modulation type (QPSK, 8PSK, 16APSK, 32APSK).
        fec_rate: FEC code rate (1/4 ... 9/10).
        amplifier_type: "TWTA" or "SSPA". Default "TWTA".
        manual_ibo_db: Override IBO in dB. If None — uses DVB-S2 recommendation.

    Returns:
        BucResult with rated power, IBO, actual power, OBO.

    Raises:
        ValueError: If rated_power_w <= 0 or ModCod is unknown.
    """
    validate_positive_finite(rated_power_w=rated_power_w)

    ibo_db = (
        manual_ibo_db
        if manual_ibo_db is not None
        else get_recommended_ibo(modulation, fec_rate)
    )
    validate_non_negative(ibo_db=ibo_db)

    obo_db = calculate_obo_from_ibo(ibo_db, amplifier_type)

    rated_power_dbw = 10 * math.log10(rated_power_w)

    # Реальная выходная мощность = номинальная - OBO
    # IBO применяется на входе, OBO — результат на выходе
    actual_power_dbw = rated_power_dbw - obo_db
    actual_power_w = 10 ** (actual_power_dbw / 10)

    return BucResult(
        rated_power_w=rated_power_w,
        rated_power_dbw=rated_power_dbw,
        ibo_db=ibo_db,
        actual_power_w=actual_power_w,
        actual_power_dbw=actual_power_dbw,
        obo_db=obo_db,
        amplifier_type=amplifier_type.upper(),
    )

#Седлать более точные значения key point
def calculate_tx_feed_losses(
    waveguide_loss_db: float = 1.0,
    connector_loss_db: float = 0.5,
    branching_loss_db: float = 0.5,
) -> TxFeedResult:
    """
    Calculate total TX feedline losses.

    Losses between BUC output and antenna feed:
    - Waveguide/coax: distributed loss along cable length
    - Connectors: loss at each connector/flange (typically 0.1 dB each)
    - Branching: diplexer, filters, combiners

    All losses must be >= 0. Negative losses are physically impossible.

    Args:
        waveguide_loss_db: Waveguide or coaxial cable loss in dB. Default 0.0.
        connector_loss_db: Sum of all connector losses in dB. Default 0.0.
        branching_loss_db: Diplexer, filter, combiner losses in dB. Default 0.0.

    Returns:
        TxFeedResult with individual and total losses.
    """
    validate_non_negative(
        waveguide_loss_db=waveguide_loss_db,
        connector_loss_db=connector_loss_db,
        branching_loss_db=branching_loss_db
    )

    total = waveguide_loss_db + connector_loss_db + branching_loss_db

    return TxFeedResult(
        waveguide_loss_db=waveguide_loss_db,
        connector_loss_db=connector_loss_db,
        branching_loss_db=branching_loss_db,
        total_loss_db=total
    )