from dataclasses import dataclass
from typing import Literal

from app.calculations.transmitter import (
    calculate_ibo_from_obo,
    calculate_obo_from_ibo,
    get_recommended_ibo,
)
from app.domain.waveform import ModCod
from app.validation.validators import validate_non_negative

BackoffSource = Literal["input", "curve", "modcod"]


@dataclass(frozen=True)
class BackOff:
    """
    Input and output back-off of an amplifier and where they come from:
      input  — both given by the user;
      curve  — one given, the other taken from the amplifier characteristic;
      modcod — none given: the DVB-S2 recommended input back-off of the ModCod, output via the characteristic.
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
) -> BackOff:
    """
    Operating point of an amplifier, filling in whatever is not given.

    Higher-order modulations tolerate less non-linearity, so without explicit values the back-off
    follows the ModCod (QPSK ≈ 0–2 dB, 8PSK ≈ 2.5–5, 16APSK ≈ 5–8, 32APSK ≈ 7–9.5 dB of input back-off).
    """
    if ibo_db is not None:
        validate_non_negative(ibo_db=ibo_db)
    if obo_db is not None:
        validate_non_negative(obo_db=obo_db)

    if ibo_db is not None and obo_db is not None:
        return BackOff(ibo_db, obo_db, "input")
    if obo_db is not None:
        return BackOff(calculate_ibo_from_obo(obo_db, amplifier_type), obo_db, "curve")
    if ibo_db is not None:
        return BackOff(ibo_db, calculate_obo_from_ibo(ibo_db, amplifier_type), "curve")

    try:
        recommended = get_recommended_ibo(modcod.modulation, modcod.fec_rate)
    except ValueError:
        raise ValueError(
            f"No recommended back-off for {modcod.modulation} {modcod.fec_rate}: enter the input or output back-off"
        ) from None
    return BackOff(recommended, calculate_obo_from_ibo(recommended, amplifier_type), "modcod")
