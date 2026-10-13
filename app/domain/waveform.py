import math
from dataclasses import dataclass
from typing import Protocol

from app.calculations.dvbs2 import DVBS2_MODCODS
from app.calculations.dvbs2x import DVBS2X_MODCODS
from app.calculations.modulation import (
    calculate_eb_n0,
    calculate_link_margin_db,
    calculate_symbol_rate_sps,
)
from app.domain.units import Frequency
from app.validation.validators import validate_finite, validate_range


@dataclass(frozen=True)
class ModCod:
    """One modulation/coding combination with its required signal quality."""

    modulation: str
    fec_rate: str
    spectral_efficiency: float  # информационных бит на символ
    ideal_es_n0_db: float
    csat_hard_limiter_db: float | None = None  # Csat/(N0·Rs) через жёсткий ограничитель (DVB-S2X)

    @property
    def required_eb_n0_db(self) -> float:
        """Eb/N0 = Es/N0 - 10*log10(spectral efficiency)."""
        return self.ideal_es_n0_db - 10 * math.log10(self.spectral_efficiency)


class ModCodCatalog(Protocol):
    """A set of available ModCods — the DVB-S2 standard or a specific modem."""

    def get(self, modulation: str, fec_rate: str) -> ModCod: ...

    def all(self) -> list[ModCod]: ...


class Dvbs2Catalog:
    """ModCods of the DVB-S2 standard (ETSI EN 302 307-1, normal FECFRAME)."""

    standard = "DVB-S2"

    def __init__(self) -> None:
        self._modcods = {
            key: ModCod(key[0], key[1], spec.spectral_efficiency, spec.ideal_es_n0_db)
            for key, spec in DVBS2_MODCODS.items()
        }

    def get(self, modulation: str, fec_rate: str) -> ModCod:
        try:
            return self._modcods[(modulation, fec_rate)]
        except KeyError:
            raise ValueError(
                f"Unknown modulation/FEC combination: {modulation} with FEC {fec_rate} in {self.standard}. "
                f"Supported combinations: {list(self._modcods)}"
            ) from None

    def all(self) -> list[ModCod]:
        return list(self._modcods.values())


class Dvbs2xCatalog(Dvbs2Catalog):
    """ModCods of DVB-S2X (ETSI EN 302 307-2): the DVB-S2 ones and the 39 that S2X adds."""

    standard = "DVB-S2X"

    def __init__(self) -> None:
        self._modcods = {
            key: ModCod(
                key[0],
                key[1],
                spec.spectral_efficiency,
                spec.ideal_es_n0_db,
                None if math.isnan(spec.csat_hard_limiter_db) else spec.csat_hard_limiter_db,
            )
            for key, spec in DVBS2X_MODCODS.items()
        }


STANDARDS = ("DVB-S2", "DVB-S2X")


@dataclass(frozen=True)
class Waveform:
    """The carrier being transmitted: ModCod, occupied bandwidth, roll-off, margin."""

    modcod: ModCod
    bandwidth: Frequency
    roll_off: float = 0.20
    implementation_margin_db: float = 1.0

    def __post_init__(self) -> None:
        validate_range(self.roll_off, 0.05, 0.35, "roll_off")
        validate_finite(implementation_margin_db=self.implementation_margin_db)

    @property
    def symbol_rate_sps(self) -> float:
        return calculate_symbol_rate_sps(self.bandwidth.hz, self.roll_off)

    @property
    def bit_rate_bps(self) -> float:
        return self.symbol_rate_sps * self.modcod.spectral_efficiency

    def eb_n0_db(self, cn0_dbhz: float) -> float:
        return calculate_eb_n0(cn0_dbhz, self.bit_rate_bps)

    def link_margin_db(self, eb_n0_db: float) -> float:
        return calculate_link_margin_db(
            eb_n0_db, self.modcod.required_eb_n0_db, self.implementation_margin_db
        )
