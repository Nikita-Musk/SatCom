"""
How far the result can move because of the values the program chose itself (AUTO).

Every value the program picks — antenna noise, LNB, losses of the stations, the intermodulation of the transponder — is typical
or calibrated, not the figure of the user's equipment. For each of them the budget is recalculated with the value lower and higher
by a plausible deviation, at the HPA power of the base calculation, and the change of the worst margin is read off. Expressed as
the HPA power that makes the change up, it shows which assumptions matter and how wide the result really is — which SatMaster
does not tell. The deviations are engineering judgement, not statistics: the spread is a guide, not a confidence interval.
"""
import copy
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.schemas.budget import BudgetRequest, BudgetResponse
from app.schemas.sensitivity import SensitivityItem, SensitivityResponse

NOTE = (
    "Отклонения — инженерная оценка разумного разброса автоматических значений, а не доверительный интервал; "
    "разброс корней из суммы квадратов предполагает независимость. Значения, которые вы ввели сами, не варьируются; system margin — выбор запаса, а не неопределённость, поэтому тоже не варьируется."
)


@dataclass(frozen=True)
class Uncertainty:
    assumption_key: str  # значение выбрано программой, пока допущение с этим ключом есть в ответе
    path: str  # поле запроса, в которое вводится изменённое значение
    label: str
    unit: str
    step: float
    base: Callable[[BudgetResponse], float | None]
    exclusive_with: tuple[str, ...] = ()


def _assumption(key: str) -> Callable[[BudgetResponse], float | None]:
    def read(response: BudgetResponse) -> float | None:
        for a in response.assumptions:
            if a.key == key and isinstance(a.value, (int, float)):
                return float(a.value)
        return None

    return read


def _intermodulation(response: BudgetResponse) -> float | None:
    value = response.cases[0].downlink.interference.intermodulation_db
    return None if value is None else float(value)


UNCERTAINTIES: tuple[Uncertainty, ...] = (
    Uncertainty("downlink.antenna_noise_temperature_k", "downlink.antenna_noise_temperature_k", "Шум антенны (downlink)", "К", 10.0, lambda r: r.derived.antenna_noise_k),
    Uncertainty("downlink.lnb_noise_figure_db", "downlink.lnb_noise_figure_db", "Шум-фактор LNB", "дБ", 0.2, _assumption("downlink.lnb_noise_figure_db"), ("downlink.lnb_temperature_k",)),
    Uncertainty("uplink.coupling_loss_db", "uplink.site.coupling_loss_db", "Coupling loss (uplink)", "дБ", 0.2, _assumption("uplink.coupling_loss_db")),
    Uncertainty("downlink.coupling_loss_db", "downlink.site.coupling_loss_db", "Coupling loss (downlink)", "дБ", 0.2, _assumption("downlink.coupling_loss_db")),
    Uncertainty("uplink.mispoint_loss_db", "uplink.site.mispoint_loss_db", "Потеря наведения (uplink)", "дБ", 0.3, _assumption("uplink.mispoint_loss_db")),
    Uncertainty("downlink.mispoint_loss_db", "downlink.site.mispoint_loss_db", "Потеря наведения (downlink)", "дБ", 0.3, _assumption("downlink.mispoint_loss_db")),
    Uncertainty("uplink.antenna_efficiency", "uplink.site.antenna_efficiency", "КПД антенны (uplink)", "", 0.05, _assumption("uplink.antenna_efficiency")),
    Uncertainty("downlink.antenna_efficiency", "downlink.site.antenna_efficiency", "КПД антенны (downlink)", "", 0.05, _assumption("downlink.antenna_efficiency")),
    Uncertainty("transponder.c_over_im_db", "satellite.transponder.c_over_im_db", "C/IM транспондера", "дБ", 2.0, _intermodulation),
    Uncertainty("uplink.hpa_c_over_imo_dbhz", "uplink.hpa_c_over_imo_dbhz", "HPA C/IMo", "дБ·Гц", 3.0, _assumption("uplink.hpa_c_over_imo_dbhz")),
    Uncertainty("uplink.interference.adjacent_satellite", "uplink.interference.adjacent_satellite_dbhz", "Csat/ASIo (uplink)", "дБ·Гц", 3.0, _assumption("uplink.interference.adjacent_satellite")),
    Uncertainty("downlink.interference.adjacent_satellite", "downlink.interference.adjacent_satellite_dbhz", "Csat/ASIo (downlink)", "дБ·Гц", 3.0, _assumption("downlink.interference.adjacent_satellite")),
)


def _set(data: dict[str, Any], path: str, value: float | None) -> None:
    *parents, leaf = path.split(".")
    node = data
    for part in parents:
        if node.get(part) is None:
            node[part] = {}
        node = node[part]
    node[leaf] = value


def worst_margin_db(response: BudgetResponse) -> float:
    return min(c.end_to_end.excess_margin_db for c in response.cases)


class BudgetSensitivity:
    def __init__(self, use_case: CalculateCarrierBudget) -> None:
        self._use_case = use_case

    def _margin(self, data: dict[str, Any]) -> float:
        return worst_margin_db(self._use_case.execute(BudgetRequest.model_validate(data)))

    def analyse(self, request: BudgetRequest) -> SensitivityResponse:
        if request.solve_for not in (None, "uplink_power"):
            raise ValueError("The sensitivity is calculated for a plain budget or for the search of the uplink power")
        base = self._use_case.execute(request)
        power_w = base.station_power.hpa_power_w
        reference = request.model_dump(mode="json")
        reference["solve_for"] = None
        if request.uplink.eirp_dbw is None and request.uplink.hpa_power_w is None:  # мощность искали: дальше она зафиксирована
            reference["uplink"]["hpa_power_w"] = power_w
        margin = self._margin(reference)

        # Сколько запаса даёт 1 дБ мощности: у линии, ограниченной помехами, меньше 1 дБ
        stronger = request.model_dump(mode="json")
        stronger["solve_for"] = None
        stronger["uplink"]["eirp_dbw"] = None
        stronger["uplink"]["hpa_power_w"] = power_w * 10 ** 0.1
        slope = max(0.05, self._margin(stronger) - margin)

        chosen = {a.key for a in base.assumptions}
        items: list[SensitivityItem] = []
        for u in UNCERTAINTIES:
            value = u.base(base)
            if value is None or u.assumption_key not in chosen:  # значение ввёл пользователь или его нет — не варьируем
                continue
            changes: list[float | None] = []
            for sign in (-1.0, 1.0):
                data = copy.deepcopy(reference)
                _set(data, u.path, value + sign * u.step)
                for other in u.exclusive_with:
                    _set(data, other, None)
                try:
                    changes.append(self._margin(data) - margin)
                except ValueError:
                    changes.append(None)
            worst = max((abs(c) for c in changes if c is not None), default=0.0)
            items.append(
                SensitivityItem(
                    key=u.assumption_key,
                    label=u.label,
                    unit=u.unit,
                    base_value=round(value, 3),
                    step=u.step,
                    margin_change_minus_db=None if changes[0] is None else round(changes[0], 3),
                    margin_change_plus_db=None if changes[1] is None else round(changes[1], 3),
                    power_equivalent_db=round(worst / slope, 3),
                )
            )
        items.sort(key=lambda i: -i.power_equivalent_db)
        spread = math.sqrt(sum(i.power_equivalent_db ** 2 for i in items))
        return SensitivityResponse(
            hpa_power_w=power_w,
            worst_margin_db=round(margin, 3),
            margin_per_power_db=round(slope, 3),
            spread_db=round(spread, 3),
            items=items,
            note=NOTE,
        )
