"""
What-if analysis on top of the carrier budget: a parameter runs through a range, or every ModCod is
tried. Every point is a full budget (the same engine as the report), so nothing is approximated.
The inverse problems ("which antenna gives a 3 dB margin?") are `solve_for` of the budget itself.
"""
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.schemas.analysis import (
    AnalysisMetrics,
    ModCodRow,
    ModCodTable,
    SweepFailure,
    SweepParameterInfo,
    SweepPoint,
    SweepResult,
)
from app.schemas.budget import BudgetRequest, BudgetResponse


@dataclass(frozen=True)
class SweepParameter:
    """A request field that can be varied. `exclusive_with` are fields of the same quantity that must be cleared."""

    key: str
    label: str
    unit: str
    path: str  # путь в запросе, через точку
    exclusive_with: tuple[str, ...] = ()


_RATES = ("carrier.information_rate_mbps", "carrier.symbol_rate_msps", "carrier.occupied_bandwidth_mhz")

PARAMETERS: dict[str, SweepParameter] = {
    p.key: p
    for p in (
        SweepParameter("uplink_antenna_diameter_m", "Диаметр антенны Uplink", "м", "uplink.site.antenna_diameter_m"),
        SweepParameter("downlink_antenna_diameter_m", "Диаметр антенны Downlink", "м", "downlink.site.antenna_diameter_m"),
        SweepParameter("hpa_power_w", "Мощность HPA", "Вт", "uplink.hpa_power_w", ("uplink.eirp_dbw",)),
        SweepParameter("uplink_eirp_dbw", "EIRP несущей в ясную погоду", "дБВт", "uplink.eirp_dbw", ("uplink.hpa_power_w",)),
        SweepParameter(
            "overall_availability_pct", "Общая доступность", "%", "availability.overall_pct", ("availability.uplink_pct", "availability.downlink_pct")
        ),
        SweepParameter("information_rate_mbps", "Информационная скорость", "Мбит/с", "carrier.information_rate_mbps", _RATES[1:]),
        SweepParameter("symbol_rate_msps", "Символьная скорость", "Мбод", "carrier.symbol_rate_msps", (_RATES[0], _RATES[2])),
        SweepParameter("transponder_bandwidth_mhz", "Полоса транспондера", "МГц", "satellite.transponder.bandwidth_mhz"),
        SweepParameter("satellite_eirp_dbw", "EIRP насыщения спутника", "дБВт", "satellite.transponder.eirp_saturation_dbw"),
        SweepParameter("satellite_g_over_t_db_k", "G/T спутника (uplink)", "дБ/К", "satellite.transponder.g_over_t_uplink_db_k"),
        SweepParameter("sfd_reference_dbw_m2", "SFD reference", "дБВт/м²", "satellite.transponder.sfd_reference_dbw_m2"),
        SweepParameter("uplink_frequency_ghz", "Частота Uplink", "ГГц", "uplink.site.frequency_ghz"),
        SweepParameter("downlink_frequency_ghz", "Частота Downlink", "ГГц", "downlink.site.frequency_ghz"),
        SweepParameter("lnb_noise_figure_db", "Шум-фактор LNB", "дБ", "downlink.lnb_noise_figure_db", ("downlink.lnb_temperature_k",)),
        SweepParameter("system_margin_db", "System margin", "дБ", "carrier.system_margin_db"),
    )
}


def _walk(data: dict[str, Any], path: str) -> tuple[dict[str, Any], str]:
    *parents, leaf = path.split(".")
    node = data
    for part in parents:
        if node.get(part) is None:
            node[part] = {}
        node = node[part]
    return node, leaf


def _with_value(request: BudgetRequest, parameter: SweepParameter, value: float) -> BudgetRequest:
    """A copy of the request with one field replaced (and its alternatives cleared), re-validated."""
    data = request.model_dump(mode="json")
    node, leaf = _walk(data, parameter.path)
    node[leaf] = value
    for other in parameter.exclusive_with:
        node, leaf = _walk(data, other)
        node[leaf] = None
    return BudgetRequest.model_validate(data)


def _error_text(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        first = exc.errors()[0]
        return f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}"
    return str(exc)


def metrics_of(response: BudgetResponse) -> AnalysisMetrics:
    space = response.space_segment
    return AnalysisMetrics(
        worst_excess_margin_db=min(c.end_to_end.excess_margin_db for c in response.cases),
        hpa_power_w=response.station_power.hpa_power_w,
        uplink_eirp_dbw=response.station_power.eirp_per_carrier_dbw,
        clear_c_over_n_db=response.cases[0].end_to_end.c_over_n_db,
        information_rate_mbps=space.information_rate_mbps,
        allocated_bandwidth_mhz=space.allocated_bandwidth_mhz,
        bandwidth_used_pct=space.bandwidth_used_pct,
        power_used_pct=space.power_used_pct,
        link_works=response.link_works,
    )


class BudgetAnalysis:
    def __init__(self, use_case: CalculateCarrierBudget) -> None:
        self._use_case = use_case

    @staticmethod
    def parameter(key: str) -> SweepParameter:
        try:
            return PARAMETERS[key]
        except KeyError:
            raise ValueError(f"Unknown parameter '{key}'. Available: {sorted(PARAMETERS)}") from None

    @staticmethod
    def parameter_info(parameter: SweepParameter, request: BudgetRequest | None = None) -> SweepParameterInfo:
        current = None
        if request is not None:
            node: Any = request.model_dump(mode="json")
            for part in parameter.path.split("."):
                node = None if node is None else node.get(part)
            current = None if node is None else float(node)
        return SweepParameterInfo(key=parameter.key, label=parameter.label, unit=parameter.unit, current_value=current)

    def parameters(self, request: BudgetRequest | None = None) -> list[SweepParameterInfo]:
        return [self.parameter_info(p, request) for p in PARAMETERS.values()]

    def _metrics(self, request: BudgetRequest) -> tuple[str, AnalysisMetrics]:
        run = self._use_case.run(request)
        return run.mode, metrics_of(self._use_case.response_of(run))

    def sweep(self, request: BudgetRequest, key: str, start: float, stop: float, steps: int) -> SweepResult:
        parameter = self.parameter(key)
        if steps < 2:
            raise ValueError("At least two points are required")
        points: list[SweepPoint] = []
        failures: list[SweepFailure] = []
        mode = "sized"
        for index in range(steps):
            value = start + (stop - start) * index / (steps - 1)
            try:
                mode, metrics = self._metrics(_with_value(request, parameter, value))
            except (ValueError, ValidationError) as exc:
                failures.append(SweepFailure(value=value, error=_error_text(exc)))
                continue
            points.append(SweepPoint(value=value, **metrics.model_dump()))
        return SweepResult(
            parameter=self.parameter_info(parameter, request), mode=mode, points=points, failures=failures
        )

    def modcod_table(self, request: BudgetRequest, target_margin_db: float = 0.0) -> ModCodTable:
        rows: list[ModCodRow] = []
        mode = "sized"
        for modcod in self._use_case.modcods_for(request.carrier.modem_id, request.carrier.standard):
            row = ModCodRow(
                modulation=modcod.modulation, fec_rate=modcod.fec_rate, spectral_efficiency=modcod.spectral_efficiency
            )
            try:
                candidate = request.model_copy(deep=True)
                candidate.carrier.modulation = modcod.modulation
                candidate.carrier.fec_rate = modcod.fec_rate
                # Порог, введённый вручную, относится к выбранному ModCod: у других ModCod он свой (из каталога)
                candidate.carrier.required_es_n0_db = None
                candidate.carrier.required_eb_n0_db = None
                mode, row.metrics = self._metrics(candidate)
                row.required_es_over_no_db = modcod.ideal_es_n0_db
            except ValueError as exc:
                row.error = str(exc)
            else:
                m = row.metrics
                fits = m.bandwidth_used_pct <= 100.0 and m.power_used_pct <= 100.0
                row.is_viable = m.worst_excess_margin_db >= target_margin_db - 0.005 and fits
            rows.append(row)

        viable = [(i, r) for i, r in enumerate(rows) if r.is_viable and r.metrics is not None]
        best: int | None = None
        if viable:
            if mode == "sized":
                best = min(viable, key=lambda item: item[1].metrics.hpa_power_w)[0]  # type: ignore[union-attr]
            else:
                best = max(viable, key=lambda item: item[1].spectral_efficiency)[0]
        return ModCodTable(mode=mode, target_margin_db=target_margin_db, rows=rows, best_index=best)
