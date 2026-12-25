from dataclasses import dataclass, field
from typing import Protocol

from app.domain.waveform import ModCod


@dataclass(frozen=True)
class Modem:
    """
    A satellite modem with its own set of ModCods and thresholds.

    A Modem is a ModCodCatalog: the thresholds are those of this device (they already
    include its implementation loss), not the ideal values of the standard.
    """

    name: str
    manufacturer: str
    modcods: tuple[ModCod, ...]
    source: str = ""  # документ, из которого взяты данные (даташит, версия, страница)
    min_symbol_rate_sps: float | None = None
    max_symbol_rate_sps: float | None = None
    # Нижний предел для отдельных модуляций (например, 32APSK и 64APSK у модулятора медленнее): модуляция → символов/с
    max_symbol_rate_by_modulation: dict[str, float] = field(default_factory=dict)
    id: int | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Modem name must not be empty")
        if not self.modcods:
            raise ValueError(f"Modem '{self.name}' must have at least one ModCod")
        keys = [(m.modulation, m.fec_rate) for m in self.modcods]
        if len(set(keys)) != len(keys):
            raise ValueError(f"Modem '{self.name}' has duplicate ModCods")
        low, high = self.min_symbol_rate_sps, self.max_symbol_rate_sps
        if low is not None and high is not None and low > high:
            raise ValueError("min_symbol_rate_sps must not exceed max_symbol_rate_sps")

    def get(self, modulation: str, fec_rate: str) -> ModCod:
        for modcod in self.modcods:
            if modcod.modulation == modulation and modcod.fec_rate == fec_rate:
                return modcod
        raise ValueError(
            f"Modem '{self.name}' does not support {modulation} with FEC {fec_rate}. "
            f"Supported: {[(m.modulation, m.fec_rate) for m in self.modcods]}"
        )

    def all(self) -> list[ModCod]:
        return list(self.modcods)

    def check_symbol_rate(self, symbol_rate_sps: float, modulation: str | None = None) -> None:
        """Raise ValueError if the symbol rate is outside the modem's supported range (for the modulation, if known)."""
        low, high = self.min_symbol_rate_sps, self.max_symbol_rate_sps
        limit = self.max_symbol_rate_by_modulation.get(modulation or "")
        if limit is not None and (high is None or limit < high):
            high = limit
        if (low is not None and symbol_rate_sps < low) or (
            high is not None and symbol_rate_sps > high
        ):
            raise ValueError(
                f"Symbol rate {symbol_rate_sps / 1e6:.3f} Msym/s is outside the range supported "
                f"by modem '{self.name}'{'' if modulation is None else f' for {modulation}'} "
                f"({_msym(low)}–{_msym(high)} Msym/s)."
            )


def _msym(value: float | None) -> str:
    return "?" if value is None else f"{value / 1e6:g}"


class ModemRepository(Protocol):
    """Storage of modems (implemented in the infrastructure layer)."""

    def list_modems(self) -> list[Modem]: ...

    def get(self, modem_id: int) -> Modem | None: ...

    def get_by_name(self, name: str) -> Modem | None: ...

    def save(self, modem: Modem) -> Modem:
        """Insert a modem, or replace the one with the same name."""
        ...
