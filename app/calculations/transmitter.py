import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from app.validation.validators import (
    validate_positive_finite,
    validate_non_negative,
)
from app.calculations.dvbs2x import DVBS2X_NEW_MODCODS, recommended_ibo_s2x_db
from app.calculations.constants import (
    AMPLIFIER_OBO_TO_IBO_MANY_CARRIERS,
    AMPLIFIER_OBO_TO_IBO_ONE_CARRIER,
    RECOMMENDED_IBO_DB,
    TWO_CARRIERS_IBO_AT_OBO_3,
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

def _carrier_class(carriers: int) -> str:
    """The characteristic depends on the carriers in the amplifier in three classes: one, two, three and more."""
    if carriers < 1:
        raise ValueError("carriers must be at least 1")
    return "one" if carriers == 1 else "two" if carriers == 2 else "many"


def _ibo_at_obo(obo_db: float, knots: dict[float, float]) -> float:
    """IBO from OBO on a table of knots: linear, not below the first value, the linear region (slope 1) beyond the last."""
    keys = sorted(knots)
    if obo_db > keys[-1]:
        return knots[keys[-1]] + (obo_db - keys[-1])
    return float(np.interp(obo_db, keys, [knots[k] for k in keys]))


@lru_cache(maxsize=None)
def _curve(amplifier_type: str, carrier_class: str) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """(OBO knots, IBO values) of the amplifier for the class of the number of carriers; both increase."""
    one = AMPLIFIER_OBO_TO_IBO_ONE_CARRIER[amplifier_type]
    many = AMPLIFIER_OBO_TO_IBO_MANY_CARRIERS[amplifier_type]
    if carrier_class == "one":
        knots = {k: v for k, v in one.items()}
    elif carrier_class == "many":
        knots = {k: v for k, v in many.items()}
    else:  # две несущие: разность одной и многих с весом, при котором кривая проходит через измеренную точку при OBO 3
        many_at_3, one_at_3 = _ibo_at_obo(3.0, many), _ibo_at_obo(3.0, one)
        weight = (TWO_CARRIERS_IBO_AT_OBO_3[amplifier_type] - many_at_3) / (one_at_3 - many_at_3)
        knots = {
            obo: _ibo_at_obo(obo, many) + weight * (_ibo_at_obo(obo, one) - _ibo_at_obo(obo, many))
            for obo in sorted(set(one) | set(many))
        }
    obos = sorted(knots)
    return tuple(obos), tuple(knots[o] for o in obos)


def _characteristic(amplifier_type: str, carriers: int) -> tuple[tuple[float, ...], tuple[float, ...]]:
    amplifier_type = amplifier_type.upper()
    if amplifier_type not in AMPLIFIER_OBO_TO_IBO_ONE_CARRIER:
        raise ValueError(f"Unknown amplifier type: '{amplifier_type}'. Supported: {list(AMPLIFIER_OBO_TO_IBO_ONE_CARRIER)}")
    return _curve(amplifier_type, _carrier_class(carriers))


def calculate_obo_from_ibo(ibo_db: float, amplifier_type: str = "TWTA", carriers: int = 4) -> float:
    """
    Calculate Output Back-Off (OBO) from Input Back-Off (IBO).

    The characteristic is SatMaster Pro's (see constants.py): it depends on the amplifier type (TWTA, LTWTA with a
    linearizer, SSPA) and on the number of carriers in it — one carrier compresses harder than several, with three or more
    the curve no longer changes. With several carriers the amplifier at saturated input gives 1 dB less than its saturated
    power (LTWTA: IBO 0 ↔ OBO 1).

    Args:
        ibo_db: Input Back-Off in dB. Must be >= 0.
        amplifier_type: "TWTA", "LTWTA" or "SSPA".
        carriers: Carriers in the amplifier (1, 2, 3 and more).

    Returns:
        Output Back-Off in dB.
    """
    validate_non_negative(ibo_db=ibo_db)
    obos, ibos = _characteristic(amplifier_type, carriers)
    if ibo_db > ibos[-1]:
        return obos[-1] + (ibo_db - ibos[-1])  # линейная область: OBO растёт вместе с IBO
    return float(np.interp(ibo_db, ibos, obos))


def calculate_ibo_from_obo(obo_db: float, amplifier_type: str = "TWTA", carriers: int = 4) -> float:
    """
    Input back-off that goes with a given output back-off (inverse of `calculate_obo_from_ibo`; an OBO below the first
    point of the curve gives the first IBO, 0 for one carrier and for the LTWTA with several).

    Args:
        obo_db: Output back-off in dB. Must be >= 0.
        amplifier_type: "TWTA", "LTWTA" or "SSPA".
        carriers: Carriers in the amplifier (1, 2, 3 and more).

    Returns:
        Input back-off in dB.
    """
    validate_non_negative(obo_db=obo_db)
    obos, ibos = _characteristic(amplifier_type, carriers)
    if obo_db > obos[-1]:
        return ibos[-1] + (obo_db - obos[-1])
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