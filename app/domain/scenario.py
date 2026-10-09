from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class Scenario:
    """A named, saved set of link budget inputs (the request payload is kept as plain data)."""

    name: str
    payload: dict[str, Any]
    description: str = ""
    id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Scenario name must not be empty")


class ScenarioNameTaken(ValueError):
    """Another scenario already uses this name."""


class ScenarioRepository(Protocol):
    def list_scenarios(self) -> list[Scenario]: ...

    def get(self, scenario_id: int) -> Scenario | None: ...

    def add(self, scenario: Scenario) -> Scenario:
        """Insert a new scenario. Raises ScenarioNameTaken if the name is in use."""
        ...

    def update(self, scenario_id: int, scenario: Scenario) -> Scenario | None:
        """Replace name, description and payload. None if there is no such scenario."""
        ...

    def delete(self, scenario_id: int) -> bool: ...
