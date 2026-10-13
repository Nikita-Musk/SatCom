"""
Values the program chooses when an optional input is left empty (AUTO) and the record of those choices.

Typical values are deliberately plain and documented; whatever they are, the report lists every one
of them so that nothing is assumed silently.
"""
from dataclasses import dataclass, field
from typing import Literal

Source = Literal["typical", "itu_map", "computed", "not_accounted"]

# Типовые значения для необязательных данных
TYPICAL_POLARIZATION_TILT_DEG = 45.0  # круговая: нейтральное допущение, пока поляризация не задана
TYPICAL_ANTENNA_EFFICIENCY = 0.65
# Потеря связи с облучателем и потеря наведения зависят от диапазона, направления и размера антенны:
# app/calculations/station_losses.py
TYPICAL_HPA_TYPE = "SSPA"  # BUC — твердотельный усилитель
TYPICAL_TRANSPONDER_TYPE = "TWTA"
TYPICAL_ROLL_OFF = 0.20
TYPICAL_SPACING_FACTOR = 1.3
TYPICAL_ALLOCATION_STEP_MHZ = 0.01
TYPICAL_SYSTEM_MARGIN_DB = 1.0  # запас на старение, температуру и неучтённое; типично 0.5–1.5 дБ
TYPICAL_ANTENNA_PATTERN = "ITU-R S.580-6"
TYPICAL_STATION_XPD_DB = 30.0  # круговая поляризация, хорошая антенна
TYPICAL_SATELLITE_XPD_DB = 30.0


@dataclass(frozen=True)
class Assumption:
    key: str
    value: float | str | None
    unit: str
    source: Source


@dataclass
class AutoInputs:
    """Collects what was chosen automatically while the request is turned into domain objects."""

    items: list[Assumption] = field(default_factory=list)

    def pick(
        self,
        key: str,
        given: float | None,
        default: float,
        unit: str = "",
        source: Source = "typical",
        record: bool = True,
    ) -> float:
        """The user's value, or `default` (recorded as an assumption unless it is a neutral zero)."""
        if given is not None:
            return given
        if record:
            self.items.append(Assumption(key, default, unit, source))
        return default

    def pick_text(self, key: str, given: str | None, default: str) -> str:
        if given is not None:
            return given
        self.items.append(Assumption(key, default, "", "typical"))
        return default

    def note(self, key: str, value: float | str | None, unit: str, source: Source) -> None:
        self.items.append(Assumption(key, value, unit, source))
