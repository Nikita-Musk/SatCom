"""
Inverse problems of the carrier budget: which antenna, which rate, which availability.

The unknown is found by bisection; every step recalculates the whole budget including the best
split of the availability between the legs, so the answer is exact (not an approximation around
one operating point). The margins are monotonic in each of these quantities.

A carrier wider than the transponder cannot be helped by anything, so such a variant counts as infeasible.
Taking more power from the transponder than it has comes from the given HPA power or EIRP (a bigger transmit
dish raises it too), so it is not a part of the search: it makes the verdict of the report red instead.
"""
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from app.application.budget_run import BudgetRun
from app.schemas.budget import AssumptionDto, BudgetRequest, BudgetResponse, SolutionDto, SolveFor

MAX_ANTENNA_DIAMETER_M = 25.0
MIN_ANTENNA_DIAMETER_M = 0.3
RELATIVE_TOLERANCE = 1e-5

Status = Literal["solved", "at_limit", "not_reachable"]


class BudgetRunner(Protocol):
    def run(self, request: BudgetRequest) -> BudgetRun: ...

    def response_of(self, run: BudgetRun) -> BudgetResponse: ...


@dataclass(frozen=True)
class _Target:
    unit: str
    increasing: bool  # запас растёт с параметром (диаметр) или убывает (скорость, доступность)


_TARGETS: dict[str, _Target] = {
    "uplink_antenna_diameter": _Target("м", increasing=True),
    "downlink_antenna_diameter": _Target("м", increasing=True),
    "information_rate": _Target("Мбит/с", increasing=False),
    "availability": _Target("%", increasing=False),
}


def _variant(request: BudgetRequest, target: str, value: float) -> BudgetRequest:
    """A copy of the request with the unknown set to `value`."""
    data: dict[str, Any] = request.model_dump(mode="json")
    if target == "uplink_antenna_diameter":
        data["uplink"]["site"]["antenna_diameter_m"] = value
    elif target == "downlink_antenna_diameter":
        data["downlink"]["site"]["antenna_diameter_m"] = value
    elif target == "information_rate":
        data["carrier"].update(information_rate_mbps=value, symbol_rate_msps=None, occupied_bandwidth_mhz=None)
        # Максимальную скорость ищут для несущей на весь транспондер: иначе у границы 90 % полосы рабочая точка
        # транспондера (одна несущая / несколько) переключалась бы посреди поиска
        if data["satellite"]["transponder"].get("carriers") is None:
            data["satellite"]["transponder"]["carriers"] = 1
    elif target == "availability":
        # ищется общая доступность: доли обеих линий снимаются, иначе они задавали бы её сами
        data["availability"].update(overall_pct=value, uplink_pct=None, downlink_pct=None)
    return BudgetRequest.model_validate(data)


class BudgetSolver:
    def __init__(self, runner: BudgetRunner) -> None:
        self._runner = runner

    def solve(self, request: BudgetRequest) -> BudgetResponse:
        target = request.solve_for
        assert target is not None
        if target == "uplink_power":
            return self._minimal_power(request)
        return self._search(request, target)

    # --- uplink power: the "MIN" of the report --------------------------------------------------

    def _minimal_power(self, request: BudgetRequest) -> BudgetResponse:
        data = request.model_dump(mode="json")
        data["uplink"].update(eirp_dbw=None, hpa_power_w=None)
        run = self._runner.run(BudgetRequest.model_validate(data))
        response = self._runner.response_of(run)
        response.solution = SolutionDto(
            target="uplink_power",
            unit="Вт",
            value=round(run.result.station_power.hpa_power_w, 4),
            status="solved",
            margin_db=run.result.worst_excess_margin_db,
        )
        return response

    # --- bisection over one quantity -------------------------------------------------------------

    def _bracket(self, request: BudgetRequest, target: str) -> tuple[float, float]:
        if target in ("uplink_antenna_diameter", "downlink_antenna_diameter"):
            return MIN_ANTENNA_DIAMETER_M, MAX_ANTENNA_DIAMETER_M
        if target == "availability":
            return 95.0, 99.99
        # Скорость: от почти нуля до такой, при которой несущая занимает весь транспондер
        run = self._runner.run(_variant(request, "information_rate", 1.0))
        spec = run.budget.carrier
        transponder_hz = run.budget.transponder.bandwidth.hz
        symbol_rate = transponder_hz / (1 + spec.roll_off)
        highest = symbol_rate * spec.modcod.spectral_efficiency / (1 + spec.overhead_pct / 100) / 1e6
        return 0.001, highest

    def _margin(self, request: BudgetRequest, target: str, value: float) -> float:
        """Worst excess margin at `value`; a value the equipment cannot handle or a too wide carrier is infeasible."""
        try:
            result = self._runner.run(_variant(request, target, value)).result
        except ValueError:
            return float("-inf")
        return result.bandwidth_margin_db

    def _search(self, request: BudgetRequest, target: SolveFor) -> BudgetResponse:
        info = _TARGETS[target]
        low, high = self._bracket(request, target)
        # Заданные пользователем данные должны считаться: ошибки входа (спутник за горизонтом и т.п.) выходим наружу
        self._runner.run(_variant(request, target, (low + high) / 2))

        def margin(value: float) -> float:
            return self._margin(request, target, value)

        value, status = self._bisect(margin, low, high, info.increasing)
        run = self._runner.run(_variant(request, target, value))
        response = self._runner.response_of(run)
        if target == "information_rate" and request.satellite.transponder.carriers is None:
            response.assumptions.append(
                AssumptionDto(
                    key="transponder.carriers", value="одна (ищется максимальная скорость несущей)", unit="", source="computed"
                )
            )
        response.solution = SolutionDto(
            target=target,
            unit=info.unit,
            value=round(value, 6),
            status=status,
            margin_db=run.result.worst_excess_margin_db,
            range_low=low,
            range_high=high,
        )
        return response

    @staticmethod
    def _bisect(
        margin: Callable[[float], float], low: float, high: float, increasing: bool
    ) -> tuple[float, Status]:
        """
        The smallest value (increasing) or the largest value (decreasing) with a non-negative margin.
        Returns the value on the working side of the limit and how the search ended.
        """
        f_low, f_high = margin(low), margin(high)
        good_end, bad_end = (high, low) if increasing else (low, high)
        f_good, f_bad = (f_high, f_low) if increasing else (f_low, f_high)
        if f_good < 0:
            return good_end, "not_reachable"
        if f_bad >= 0:
            return bad_end, "at_limit"
        good, bad = good_end, bad_end
        tolerance = RELATIVE_TOLERANCE * (high - low)
        while abs(good - bad) > tolerance:
            middle = (good + bad) / 2
            if margin(middle) >= 0:
                good = middle
            else:
                bad = middle
        return good, "solved"
