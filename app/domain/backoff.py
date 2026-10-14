from dataclasses import dataclass
from typing import Literal

from app.calculations.transmitter import (
    calculate_ibo_from_obo,
    calculate_obo_from_ibo,
    get_recommended_ibo,
)
from app.calculations.single_carrier import single_carrier_twta_point
from app.domain.waveform import ModCod
from app.validation.validators import validate_non_negative

BackoffSource = Literal["input", "curve", "modcod", "balanced", "spare_power", "power_limited", "typical"]


@dataclass(frozen=True)
class BackOff:
    """
    Input and output back-off of an amplifier and where they come from:
      input  — both given by the user;
      typical — the output back-off is the typical value of the methodology, the input back-off follows from the characteristic;
      balanced — chosen by the budget so that the carrier's share of the transponder power equals its share of the bandwidth;
      spare_power — the balanced point would be deeper than the typical one: the transponder keeps power the carrier does not need;
      power_limited — the balanced point would be closer to saturation than the carrier's modulation allows: the transponder
                      has not enough power for the carrier;
      curve  — one given, the other taken from the amplifier characteristic;
      modcod — none given: the operating point for the ModCod (a single carrier through a TWTA: the measured
               optimum of EBU Technical Review 2007, see app/calculations/single_carrier.py; any other amplifier:
               the recommended input back-off of the ModCod and the output back-off from its characteristic).
    """

    ibo_db: float
    obo_db: float
    source: BackoffSource

    @property
    def compression_db(self) -> float:
        """How much the amplifier compresses at this operating point (IBO − OBO)."""
        return self.ibo_db - self.obo_db


def resolve_backoff(
    amplifier_type: str,
    modcod: ModCod,
    ibo_db: float | None = None,
    obo_db: float | None = None,
    single_carrier: bool = False,
) -> BackOff:
    """
    Operating point of an amplifier, filling in whatever is not given.

    Higher-order modulations tolerate less non-linearity, so without explicit values the back-off follows
    the modulation. A TWTA carrying one carrier runs at the published optimum: QPSK IBO 0 / OBO 0.3 dB,
    8PSK 1 / 0.4, 16APSK 4 / 1.6, 32APSK 7 / 3.2. With several carriers in the transponder the
    intermodulation decides: give the back-off yourself.
    """
    if ibo_db is not None:
        validate_non_negative(ibo_db=ibo_db)
    if obo_db is not None:
        validate_non_negative(obo_db=obo_db)

    if ibo_db is not None and obo_db is not None:
        return BackOff(ibo_db, obo_db, "input")
    if obo_db is not None:
        return BackOff(calculate_ibo_from_obo(obo_db, amplifier_type, single_carrier), obo_db, "curve")
    if ibo_db is not None:
        return BackOff(ibo_db, calculate_obo_from_ibo(ibo_db, amplifier_type, single_carrier), "curve")

    if amplifier_type.upper() in ("TWTA", "LTWTA"):  # у LTWTA со своим линеаризатором точки не опубликованы: берутся точки TWTA (с запасом)
        point = single_carrier_twta_point(modcod.modulation, modcod.fec_rate)
        if point is not None:
            return BackOff(point[0], point[1], "modcod")

    try:
        recommended = get_recommended_ibo(modcod.modulation, modcod.fec_rate)
    except ValueError:
        raise ValueError(
            f"No recommended back-off for {modcod.modulation} {modcod.fec_rate}: enter the input or output back-off"
        ) from None
    return BackOff(recommended, calculate_obo_from_ibo(recommended, amplifier_type, single_carrier), "modcod")
