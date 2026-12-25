from pydantic import BaseModel, Field


class SensitivityItem(BaseModel):
    key: str = Field(description="The automatic value that was varied, e.g. downlink.antenna_noise_temperature_k")
    label: str
    unit: str
    base_value: float = Field(description="The value the program chose")
    step: float = Field(description="Plausible deviation of that value, ± in the unit")
    margin_change_minus_db: float | None = Field(description="Change of the worst margin when the value is lower by `step`; null: the budget fails")
    margin_change_plus_db: float | None = Field(description="Change of the worst margin when the value is higher by `step`; null: the budget fails")
    power_equivalent_db: float = Field(
        description="The larger of the two deviations expressed as the HPA power (dB) that makes it up: how much the result moves"
    )


class SensitivityResponse(BaseModel):
    hpa_power_w: float = Field(description="HPA power of the base calculation (given or found)")
    worst_margin_db: float = Field(description="Worst margin of the two rain situations at that power")
    margin_per_power_db: float = Field(description="How much the margin grows with 1 dB of power (below 1 when interference limits the link)")
    spread_db: float = Field(description="Root sum of squares of the power equivalents: the spread of the HPA power (±, dB) due to the automatic values")
    items: list[SensitivityItem] = Field(description="The automatic values that matter, the largest effect first")
    note: str
