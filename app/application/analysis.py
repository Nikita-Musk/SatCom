"""
What-if analysis on top of the link budget use case: parameter sweeps, ModCod comparison and
inverse problems ("which antenna size gives a 3 dB margin?").
"""
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.application.calculate_link_budget import CalculateLinkBudget
from app.schemas.analysis import (
    ModCodRow,
    ModCodTable,
    SolveResult,
    SweepParameterInfo,
    SweepPoint,
    SweepResult,
)
from app.application.calculate_link_budget import Calculation
from app.schemas.link_budget import LinkBudgetRequest


@dataclass(frozen=True)
class SweepParameter:
    """A request field that can be varied. `scale` converts the user's unit into the request's unit."""

    key: str
    label: str
    unit: str
    path: str  # путь в запросе, через точку
    scale: float = 1.0


PARAMETERS: dict[str, SweepParameter] = {
    p.key: p
    for p in (
        SweepParameter("tx_antenna_diameter_m", "Диаметр передающей антенны", "м", "transmit_side.antenna_diameter_m"),
        SweepParameter("rx_antenna_diameter_m", "Диаметр приёмной антенны", "м", "receive_side.antenna_diameter_m"),
        SweepParameter("tx_power_w", "Мощность передатчика", "Вт", "transmit_side.tx_power_w"),
        SweepParameter("availability_pct", "Доступность", "%", "propagation.availability_pct"),
        SweepParameter("bandwidth_mhz", "Полоса сигнала", "МГц", "link_params.bandwidth_hz", scale=1e6),
        SweepParameter("satellite_eirp_dbw", "EIRP спутника", "дБВт", "satellite.eirp_dbw"),
        SweepParameter("satellite_g_over_t_db_k", "G/T спутника", "дБ/К", "satellite.g_over_t_db_k"),
        SweepParameter("noise_figure_db", "Шум-фактор LNB", "дБ", "receive_side.noise_figure_db"),
        SweepParameter("uplink_frequency_ghz", "Частота uplink", "ГГц", "link_params.uplink_frequency_ghz"),
        SweepParameter("downlink_frequency_ghz", "Частота downlink", "ГГц", "link_params.downlink_frequency_ghz"),
        SweepParameter("implementation_margin_db", "Запас на реализацию", "дБ", "link_params.implementation_margin_db"),
    )
}


def _read_path(data: dict[str, Any], path: str) -> Any:
    node: Any = data
    for part in path.split("."):
        node = node[part]
    return node


def _with_value(request: LinkBudgetRequest, path: str, value: float) -> LinkBudgetRequest:
    """A copy of the request with one nested field replaced (and re-validated)."""
    data = request.model_dump(mode="json")
    *parents, leaf = path.split(".")
    node: Any = data
    for part in parents:
        node = node[part]
    node[leaf] = value
    return LinkBudgetRequest.model_validate(data)


def _error_text(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        first = exc.errors()[0]
        return f"{'.'.join(str(p) for p in first['loc'])}: {first['msg']}"
    return str(exc)


class LinkAnalysis:
    def __init__(self, use_case: CalculateLinkBudget) -> None:
        self._use_case = use_case

    @staticmethod
    def parameter(key: str) -> SweepParameter:
        try:
            return PARAMETERS[key]
        except KeyError:
            raise ValueError(f"Unknown parameter '{key}'. Available: {sorted(PARAMETERS)}") from None

    @staticmethod
    def parameter_info(parameter: SweepParameter, request: LinkBudgetRequest | None = None) -> SweepParameterInfo:
        current = None
        if request is not None:
            current = float(_read_path(request.model_dump(mode="json"), parameter.path)) / parameter.scale
        return SweepParameterInfo(key=parameter.key, label=parameter.label, unit=parameter.unit, current_value=current)

    def parameters(self, request: LinkBudgetRequest | None = None) -> list[SweepParameterInfo]:
        return [self.parameter_info(p, request) for p in PARAMETERS.values()]

    # --- evaluation --------------------------------------------------------------------

    def _evaluate(self, request: LinkBudgetRequest, parameter: SweepParameter, value: float) -> Calculation:
        return self._use_case.run(_with_value(request, parameter.path, value * parameter.scale))

    # --- sweep -------------------------------------------------------------------------

    def sweep(self, request: LinkBudgetRequest, key: str, start: float, stop: float, steps: int) -> SweepResult:
        parameter = self.parameter(key)
        if steps < 2:
            raise ValueError("At least two points are required")
        points = []
        for index in range(steps):
            value = start + (stop - start) * index / (steps - 1)
            try:
                calculation = self._evaluate(request, parameter, value)
            except (ValueError, ValidationError) as exc:
                points.append(SweepPoint(value=value, error=_error_text(exc)))
                continue
            r = calculation.result
            points.append(
                SweepPoint(
                    value=value,
                    link_margin_db=round(r.link_margin_db, 4),
                    cn_db=round(r.cn_db, 4),
                    cn_uplink_db=round(r.uplink.cn_db, 4),
                    cn_downlink_db=round(r.downlink.cn_db, 4),
                    eb_n0_db=round(r.eb_n0_db, 4),
                    bit_rate_mbps=round(calculation.budget.waveform.bit_rate_bps / 1e6, 4),
                    is_viable=r.is_viable,
                )
            )
        return SweepResult(parameter=self.parameter_info(parameter, request), points=points)

    # --- ModCod comparison -------------------------------------------------------------

    def modcod_table(self, request: LinkBudgetRequest, target_margin_db: float = 0.0) -> ModCodTable:
        rows: list[ModCodRow] = []
        for modcod in self._use_case.modcods_for(request.link_params.modem_id):
            row = ModCodRow(
                modulation=modcod.modulation,
                fec_rate=modcod.fec_rate,
                spectral_efficiency=modcod.spectral_efficiency,
            )
            try:
                candidate = request.model_copy(deep=True)
                candidate.link_params.modulation = modcod.modulation
                candidate.link_params.fec_rate = modcod.fec_rate
                calculation = self._use_case.run(candidate)
            except ValueError as exc:
                row.error = str(exc)
            else:
                r = calculation.result
                row.required_eb_n0_db = round(r.required_eb_n0_db, 4)
                row.bit_rate_mbps = round(calculation.budget.waveform.bit_rate_bps / 1e6, 4)
                row.link_margin_db = round(r.link_margin_db, 4)
                row.is_viable = r.link_margin_db >= target_margin_db
            rows.append(row)

        viable = [(i, r.bit_rate_mbps or 0.0) for i, r in enumerate(rows) if r.is_viable]
        best = max(viable, key=lambda item: item[1])[0] if viable else None
        return ModCodTable(target_margin_db=target_margin_db, rows=rows, best_index=best)

    # --- inverse problem ---------------------------------------------------------------

    def solve(
        self,
        request: LinkBudgetRequest,
        key: str,
        target_margin_db: float,
        low: float,
        high: float,
        max_iterations: int = 80,
    ) -> SolveResult:
        """
        Find the parameter value at which the link margin equals the target, by bisection.
        Assumes the margin changes monotonically between `low` and `high`; this is checked by
        requiring the target to lie between the margins at both ends.
        """
        parameter = self.parameter(key)
        info = self.parameter_info(parameter, request)
        if not low < high:
            return SolveResult(parameter=info, status="error", message="low must be less than high")

        def margin(value: float) -> float:
            return self._evaluate(request, parameter, value).result.link_margin_db

        try:
            f_low, f_high = margin(low) - target_margin_db, margin(high) - target_margin_db
        except (ValueError, ValidationError) as exc:
            return SolveResult(parameter=info, status="error", message=_error_text(exc))
        base = {"margin_at_low_db": f_low + target_margin_db, "margin_at_high_db": f_high + target_margin_db}

        if f_low * f_high > 0:
            return SolveResult(
                parameter=info,
                status="not_bracketed",
                message=(
                    f"Запас {base['margin_at_low_db']:.2f} дБ при {low:g} и {base['margin_at_high_db']:.2f} дБ "
                    f"при {high:g}: целевое значение {target_margin_db:g} дБ вне этого диапазона."
                ),
                **base,
            )

        lo, hi = low, high
        value, f_value = lo, f_low
        for _ in range(max_iterations):
            value = (lo + hi) / 2
            try:
                f_value = margin(value) - target_margin_db
            except (ValueError, ValidationError) as exc:
                return SolveResult(parameter=info, status="error", message=_error_text(exc), **base)
            if abs(f_value) < 1e-6 or (hi - lo) <= 1e-12 * (high - low):
                break
            if f_low * f_value <= 0:
                hi = value
            else:
                lo, f_low = value, f_value
        return SolveResult(
            parameter=info,
            status="solved",
            value=value,
            link_margin_db=f_value + target_margin_db,
            **base,
        )

