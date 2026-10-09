from dataclasses import dataclass

from app.calculations.transmitter import calculate_buc_power
from app.domain.units import Power
from app.domain.waveform import ModCod
from app.validation.validators import validate_non_negative


@dataclass(frozen=True)
class AmplifierOperatingPoint:
    kind: str
    saturated_power: Power
    ibo_db: float
    obo_db: float
    output_power: Power


@dataclass(frozen=True)
class Amplifier:
    """
    High-power amplifier (BUC/HPA) driven with input back-off to keep the carrier linear.

    The output power is the saturated power reduced by the output back-off that
    corresponds to the chosen IBO. If `ibo_db` is not given, the DVB-S2 recommended IBO
    for the ModCod is used.
    """

    saturated_power: Power
    kind: str = "TWTA"  # TWTA или SSPA
    ibo_db: float | None = None

    def __post_init__(self) -> None:
        if self.ibo_db is not None:
            validate_non_negative(ibo_db=self.ibo_db)

    def operating_point(self, modcod: ModCod) -> AmplifierOperatingPoint:
        result = calculate_buc_power(
            rated_power_w=self.saturated_power.watts,
            modulation=modcod.modulation,
            fec_rate=modcod.fec_rate,
            amplifier_type=self.kind,
            manual_ibo_db=self.ibo_db,
        )
        return AmplifierOperatingPoint(
            kind=result.amplifier_type,
            saturated_power=self.saturated_power,
            ibo_db=result.ibo_db,
            obo_db=result.obo_db,
            output_power=Power(result.actual_power_w),
        )
