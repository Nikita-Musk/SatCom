from pydantic import BaseModel, Field

from app.schemas.budget import BudgetRequest


class SweepParameterInfo(BaseModel):
    key: str
    label: str
    unit: str
    current_value: float | None = Field(None, description="Value in the given request; null when it is AUTO")


class SweepRequest(BaseModel):
    request: BudgetRequest
    parameter: str
    start: float
    stop: float
    steps: int = Field(11, ge=2, le=60, description="Number of points, both ends included")


class AnalysisMetrics(BaseModel):
    """What is read off one calculation of the budget."""

    worst_excess_margin_db: float = Field(description="Smallest excess margin of Clear, Rain Up and Rain Dn")
    hpa_power_w: float
    uplink_eirp_dbw: float
    clear_c_over_n_db: float
    information_rate_mbps: float
    allocated_bandwidth_mhz: float
    bandwidth_used_pct: float
    power_used_pct: float
    link_works: bool


class SweepPoint(AnalysisMetrics):
    value: float


class SweepFailure(BaseModel):
    value: float
    error: str  # точка не посчитана (например, спутник ниже горизонта)


class SweepResult(BaseModel):
    parameter: SweepParameterInfo
    mode: str = Field(description="sized / eirp / hpa_power: what is held fixed while the parameter runs")
    points: list[SweepPoint]
    failures: list[SweepFailure]


class ModCodTableRequest(BaseModel):
    request: BudgetRequest
    target_margin_db: float = Field(0.0, description="Smallest excess margin that counts as a working link, dB")


class ModCodRow(BaseModel):
    modulation: str
    fec_rate: str
    spectral_efficiency: float
    required_es_over_no_db: float | None = None
    metrics: AnalysisMetrics | None = None
    is_viable: bool | None = None
    error: str | None = None


class ModCodTable(BaseModel):
    mode: str
    target_margin_db: float
    rows: list[ModCodRow]
    best_index: int | None = Field(
        description=(
            "Fixed power: the working ModCod with the highest spectral efficiency (the narrowest carrier). "
            "Sized power: the one that needs the least HPA power and fits the transponder"
        )
    )
