from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.link_budget import LinkBudgetRequest


class SweepParameterInfo(BaseModel):
    key: str
    label: str
    unit: str
    current_value: float | None = None  # значение в переданном сценарии (для подсказки диапазона)


class SweepRequest(BaseModel):
    request: LinkBudgetRequest
    parameter: str
    start: float
    stop: float
    steps: int = Field(21, ge=2, le=200, description="Number of points, both ends included")


class SweepPoint(BaseModel):
    value: float
    link_margin_db: float | None = None
    cn_db: float | None = None
    cn_uplink_db: float | None = None
    cn_downlink_db: float | None = None
    eb_n0_db: float | None = None
    bit_rate_mbps: float | None = None
    is_viable: bool | None = None
    error: str | None = None  # точка не посчитана (например, спутник ниже горизонта)


class SweepResult(BaseModel):
    parameter: SweepParameterInfo
    points: list[SweepPoint]


class ModCodTableRequest(BaseModel):
    request: LinkBudgetRequest
    target_margin_db: float = Field(0.0, description="Minimum link margin that counts as a working link, dB")


class ModCodRow(BaseModel):
    modulation: str
    fec_rate: str
    spectral_efficiency: float
    required_eb_n0_db: float | None = None
    bit_rate_mbps: float | None = None
    link_margin_db: float | None = None
    is_viable: bool | None = None  # запас не меньше целевого
    error: str | None = None


class ModCodTable(BaseModel):
    target_margin_db: float
    rows: list[ModCodRow]
    best_index: int | None  # индекс строки с наибольшей скоростью среди подходящих


class SolveRequest(BaseModel):
    request: LinkBudgetRequest
    parameter: str
    target_margin_db: float = Field(0.0, description="Link margin to reach, dB")
    low: float
    high: float


class SolveResult(BaseModel):
    parameter: SweepParameterInfo
    status: Literal["solved", "not_bracketed", "error"]
    value: float | None = None
    link_margin_db: float | None = None  # запас при найденном значении
    margin_at_low_db: float | None = None
    margin_at_high_db: float | None = None
    message: str = ""
