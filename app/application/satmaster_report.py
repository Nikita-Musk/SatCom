"""
SatMaster Pro HTML report → our budget request, and a row-by-row comparison of the two calculations.

A report (the "Output Page" that SatMaster Pro writes) holds every input and every result, so the budget can be
recalculated here with exactly the same inputs and compared with SatMaster:

  * `parse_report` — the tables of the HTML page by their titles, cells keep their column (an empty cell is a
    value that belongs to the other leg);
  * `request_from_report` — the inputs of the report as a `BudgetRequest`, everything typed (nothing AUTO), so
    the budget does what SatMaster did;
  * `compare` — two ways: with the weather printed in the report (`printed`: only the budget formulas are compared,
    the tolerance is the rounding of the printed values) and with our own ITU-R weather and the sized power
    (`itu`: the whole program against SatMaster, the difference is the propagation models and the AUTO search).

The reports are private data: the files are read at run time, nothing from them is stored in the repository.
"""
import html
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.calculations.constants import COSMIC_BACKGROUND_K, MEAN_RADIATING_TEMPERATURE_K, REFERENCE_TEMPERATURE_K
from app.calculations.noise import calculate_clear_sky_antenna_noise
from app.domain.antenna import Antenna
from app.domain.carrier_budget import BudgetPropagation
from app.domain.earth_station import GroundLocation
from app.domain.propagation import ItuPropagationModel, LinkGeometry, PathLoss, PropagationConditions
from app.domain.units import Distance, Frequency
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog
from app.schemas.budget import BudgetRequest, BudgetResponse

SECTIONS = (
    "Link Input Parameters",
    "Satellite Input Parameters",
    "Carrier/Link Input Parameters",
    "Calculations at Saturation",
    "General Calculations",
    "Uplink Calculation",
    "Downlink Calculation",
    "Totals per Carrier (End-to-End)",
    "EIRP Density Calculations",
    "Earth Station Power Requirements",
    "Space Segment Utilization",
)

# Поляризация SatMaster → наша: «Vertical» — вертикальная (наклон 90° минус скос), «Horizontal» — горизонтальная
# (наклон = скос), «Circular» — 45°. Проверено по дождю отчёта 1 и серии из 5 спутников: см. satmaster_report_analysis.md
POLARIZATIONS = {"horizontal", "vertical", "circular"}

# Приземная температура, если отчёт не позволяет вычислить температуру дождя (дождя в нём нет)
FALLBACK_RAIN_TEMPERATURE_K = 280.0


class ReportError(ValueError):
    """The text is not a SatMaster Pro report, or something the budget needs is missing in it."""


@dataclass(frozen=True)
class Row:
    label: str
    cells: tuple[str, ...]  # без подписи; пустая ячейка сохраняет своё место


class SatmasterReport:
    """The tables of a SatMaster Pro HTML report."""

    def __init__(self, text: str) -> None:
        self.header: dict[str, str] = {}
        self.sections: dict[str, list[Row]] = {}
        tables = re.findall(r"<table.*?</table>", text, flags=re.S | re.I)
        if not tables:
            raise ReportError("There is no table in the text: it is not a SatMaster Pro report")
        for table in tables:
            parsed = (self._row(r) for r in re.findall(r"<tr[^>]*>(.*?)(?=<tr|</table>)", table, flags=re.S | re.I))
            rows = [r for r in parsed if r is not None]
            if not rows:
                continue
            title = rows[0].label
            known = next((s for s in SECTIONS if title.startswith(s)), None)
            if known:
                self.sections[known] = rows[1:]
            else:
                self.header.update({r.label: r.cells[0] for r in rows if r.cells and r.label})
        missing = [s for s in SECTIONS if s not in self.sections]
        if missing:
            raise ReportError(f"The report lacks the tables: {', '.join(missing)}")

    @staticmethod
    def _row(markup: str) -> Row | None:
        cells = [
            re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", c))).strip()
            for c in re.split(r"<td[^>]*>", markup)[1:]
        ]
        if not cells or (cells[0] == "" and not any(cells)):
            return None
        return Row(cells[0], tuple(cells[1:]))

    def cell(self, section: str, label: str, column: int = 0, occurrence: int = 0) -> str:
        matches = [r for r in self.sections[section] if r.label == label]
        try:
            return matches[occurrence].cells[column]
        except IndexError:
            raise ReportError(f"Row '{label}' (column {column}) is not in '{section}'") from None

    def has(self, section: str, label: str) -> bool:
        return any(r.label == label for r in self.sections[section])

    def number(self, section: str, label: str, column: int = 0, occurrence: int = 0) -> float:
        text = self.cell(section, label, column, occurrence)
        try:
            return float(text)
        except ValueError:
            raise ReportError(f"Row '{label}' in '{section}' is not a number: '{text}'") from None

    def is_auto(self, section: str, label: str, column: int = 0) -> bool:
        return self.cell(section, label, column).strip().upper() in ("AUTO", "MIN", "")


def parse_report(text: str) -> SatmasterReport:
    return SatmasterReport(text)


# --- the inputs of the report as a request ---------------------------------------------------------------------------

INPUTS, SATELLITE, CARRIER, SATURATION, GENERAL, UPLINK, DOWNLINK, TOTALS, DENSITY, POWER, SPACE = SECTIONS

# Строки, которые мы осознанно не воспроизводим: (таблица, строка, колонки или None — все, причина, действует и при печатной погоде)
_XPD_NOTE = (
    "SatMaster считает XPD в дожде по своей формуле (52.8 / 59.9 дБ в Ku, 88.5 / 120.3 дБ в C при круговой "
    "поляризации; она зависит и от скоса поляризации), мы — по ITU-R P.618 (около 32 / 35 дБ)"
)
KNOWN_DIFFERENCES: tuple[tuple[str, str, tuple[str, ...] | None, str, bool], ...] = (
    ("General Calculations", "XPD during rain", None, _XPD_NOTE, False),
    (
        "Uplink Calculation",
        "C/CCI",
        ("Rain Up",),
        "В дожде SatMaster объединяет C/CCI со своей XPD (comb(C/CCI, XPD) подтверждено на 7 отчётах; до 0.8 дБ при "
        "угле места 17° и дожде 6 дБ); формулу его XPD мы не знаем, а с P.618 эффект был бы в разы больше",
        True,
    ),
    (
        "Downlink Calculation",
        "C/CCI",
        ("Rain Dn",),
        "В дожде SatMaster объединяет C/CCI со своей XPD (см. то же для uplink)",
        True,
    ),
)

# ITU-R P.618 действует для доступности до 99.999 %
MAX_MODEL_AVAILABILITY_PCT = 99.999
# Общая доступность, которую принимает бюджет (каждая линия не менее неё и не выше 99.999 %)
MAX_OVERALL_AVAILABILITY_PCT = 99.99


def _coordinate(text: str) -> float:
    match = re.fullmatch(r"\s*([0-9.]+)\s*([NSEW])\s*", text)
    if not match:
        raise ReportError(f"A coordinate like '50.00N' is expected, got '{text}'")
    value = float(match[1])
    return -value if match[2] in "SW" else value


def _modcod(report: SatmasterReport) -> tuple[str, str, str]:
    """(standard, modulation, FEC) from 'DVBS2,normal frame,8-PSK (2/3),no pilots'."""
    line = report.header.get("Modcod", "")
    match = re.search(r"(DVBS2X?)\s*,.*?,\s*(\d+)-?(A?PSK) \(([\d/]+(?:-L)?)\)", line)
    if not match:
        raise ReportError(f"The Modcod line is not understood: '{line}'")
    order, family = int(match[2]), match[3]
    modulation = "QPSK" if (order, family) == (4, "PSK") else f"{order}{family}"
    return ("DVB-S2X" if match[1] == "DVBS2X" else "DVB-S2"), modulation, match[4]


def _site(report: SatmasterReport, column: int) -> dict[str, float | str | None]:
    gain_or_efficiency = report.cell(INPUTS, "Antenna efficiency or gain (+ or - prefix)", column).strip()
    site: dict[str, float | str | None] = {
        "latitude_deg": _coordinate(report.cell(INPUTS, "Site latitude", column)),
        "longitude_deg": _coordinate(report.cell(INPUTS, "Site longitude", column)),
        "altitude_m": report.number(INPUTS, "Site altitude", column) * 1000.0,
        "frequency_ghz": report.number(INPUTS, "Frequency", column),
        "antenna_diameter_m": report.number(INPUTS, "Antenna aperture", column),
        "coupling_loss_db": report.number(INPUTS, "Coupling loss", column),
        "mispoint_loss_db": report.number(INPUTS, "Antenna mispoint loss", column),
        "other_losses_db": report.number(INPUTS, "Other path losses (site diversity gain -ve)", column),
    }
    if gain_or_efficiency[:1] in "+-":  # префикс «+» — усиление в дБи, иначе КПД в процентах
        site["antenna_gain_dbi"] = float(gain_or_efficiency)
    else:
        site["antenna_efficiency"] = float(gain_or_efficiency) / 100.0
    polarization = report.cell(INPUTS, "Polarization", column).strip().lower()
    if polarization in POLARIZATIONS:
        site["polarization"] = polarization
    return site


def _densities(report: SatmasterReport, occurrence: int) -> dict[str, float]:
    column = occurrence  # у Up значения в первой колонке, у Down — во второй
    return {
        "adjacent_channel_dbhz": report.number(INPUTS, "Csat/ACIo", column, occurrence),
        "adjacent_satellite_dbhz": report.number(INPUTS, "Csat/ASIo", column, occurrence),
        "co_channel_dbhz": report.number(INPUTS, "Csat/CCIo", column, occurrence),
    }


def rain_temperature_k(report: SatmasterReport) -> float | None:
    """
    The temperature of rain that SatMaster used for the system noise in the downlink rain case, found from the report
    by the chain of `CarrierBudget._system_noise_k`; None when that case has no rain to judge by. The sky noise fades in
    rain, the ground noise (T_antenna − T_sky) does not.
    """
    absorption_db = report.number(DOWNLINK, "Rain attenuation", 2) + report.number(DOWNLINK, "Cloud attenuation", 2)
    fade = 1.0 - 10 ** (-absorption_db / 10)
    if fade < 0.01:
        return None
    antenna_k = report.number(INPUTS, "Antenna noise", 1)
    sky_k = calculate_clear_sky_antenna_noise(report.number(DOWNLINK, "Total attenuation (gas-rain-cloud-scintillation)", 0), MEAN_RADIATING_TEMPERATURE_K)
    ground_k = max(0.0, antenna_k - sky_k)
    coupling = 10 ** (report.number(INPUTS, "Coupling loss", 1) / 10)
    lnb_text = report.cell(INPUTS, "LNB noise figure or temp (+ prefix)", 1).strip()
    lnb_k = float(lnb_text) if lnb_text.startswith("+") else REFERENCE_TEMPERATURE_K * (10 ** (float(lnb_text) / 10) - 1)
    feed_k = REFERENCE_TEMPERATURE_K * (1 - 1 / coupling)
    antenna_part = (report.number(DOWNLINK, "Total system noise", 2) - feed_k - lnb_k) * coupling
    return float((antenna_part - (antenna_k - ground_k + COSMIC_BACKGROUND_K) * (1 - fade) - ground_k) / fade)


def is_loading_plan(report: SatmasterReport) -> bool:
    """The carriers are typed and the HPA power is MIN: SatMaster plans the load (1/N of the power) and finds the availability."""
    return not report.is_auto(SATELLITE, "Carriers per transponder") and report.cell(INPUTS, "Required HPA power").strip().upper() == "MIN"


def request_from_report(
    report: SatmasterReport,
    *,
    rainfall_map: str = "ITU-R P.837-6",
    own_antenna_noise: bool = False,
    report_rain_temperature: bool = True,
    own_backoff: bool = False,
    own_availability: bool = False,
) -> tuple[BudgetRequest, list[str]]:
    """
    The request that repeats the report, and the notes about what the budget cannot repeat (ALC, pilots, …).
    The uplink power is sized when the report asks for MIN, otherwise it is the power the report gives. The antenna
    noise is the report's number, or (own_antenna_noise) left AUTO to be calculated by the program; the rain temperature
    is the one the report implies, or (report_rain_temperature=False) the program's own. An IBO that the report left AUTO
    is taken from the report as printed, or (own_backoff) found by the program from the amplifier characteristic. With
    own_availability the availability is left AUTO: for a typed number of carriers SatMaster takes the power from the
    loading plan and prints the highest availability that power allows (see `is_loading_plan`).
    """
    notes: list[str] = []
    standard, modulation, fec = _modcod(report)
    if "short frame" in report.header.get("Modcod", ""):
        notes.append("Короткий кадр: порог берётся из отчёта, а спектральная эффективность — для нормального кадра")
    pilots = "pilots" in report.header.get("Modcod", "") and "no pilots" not in report.header.get("Modcod", "")
    if report.number(SATELLITE, "Satellite ALC") > 0:
        notes.append("Satellite ALC > 0: автоматическая регулировка уровня спутника не моделируется")

    uplink: dict[str, object] = {
        "site": _site(report, 0),
        "interference": _densities(report, 0),
        "hpa_c_over_imo_dbhz": report.number(INPUTS, "HPA C/IMo"),
        "hpa_output_backoff_db": report.number(INPUTS, "Uplink station HPA output back-off"),
        "power_control_db": report.number(INPUTS, "Uplink power control available"),
        "carriers_per_hpa": int(report.number(INPUTS, "Number of carriers / HPA")),
    }
    required_power = report.cell(INPUTS, "Required HPA power")
    if required_power.strip().upper() != "MIN":
        uplink["hpa_power_w"] = float(required_power)

    lnb_text = report.cell(INPUTS, "LNB noise figure or temp (+ prefix)", 1).strip()
    downlink: dict[str, object] = {
        "site": _site(report, 1),
        "interference": _densities(report, 1),
        **({} if own_antenna_noise else {"antenna_noise_temperature_k": report.number(INPUTS, "Antenna noise", 1)}),
        # Шум LNB: «+» — температура в кельвинах, иначе шум-фактор в дБ
        **(
            {"lnb_temperature_k": float(lnb_text)}
            if lnb_text.startswith("+")
            else {"lnb_noise_figure_db": float(lnb_text)}
        ),
    }

    temperature = rain_temperature_k(report) if report_rain_temperature else None
    if temperature is not None:
        downlink["mean_radiating_temperature_k"] = round(temperature, 2)

    transponder: dict[str, object] = {
        "type": report.cell(SATELLITE, "Transponder type").strip().upper(),
        "sfd_reference_dbw_m2": report.number(SATELLITE, "SFD Reference"),
        "g_over_t_reference_db_k": report.number(SATELLITE, "G/T Reference"),
        "g_over_t_uplink_db_k": report.number(SATELLITE, "Receive G/T"),
        "attenuator_pad_db": report.number(SATELLITE, "Attenuator pad (gain step)"),
        "eirp_saturation_dbw": report.number(SATELLITE, "EIRP (saturation)"),
        "bandwidth_mhz": report.number(SATELLITE, "Transponder bandwidth"),
        "obo_total_db": report.number(SATELLITE, "Output back off total"),
    }
    if not report.is_auto(SATELLITE, "Input back off total"):
        transponder["ibo_total_db"] = report.number(SATELLITE, "Input back off total")
        transponder["c_over_im_db"] = report.number(SATELLITE, "C/IM")
    elif own_backoff:
        notes.append("IBO и C/IM у SatMaster AUTO: считаются по нашей характеристике усилителя и закону C/IM (тип, IBO, диапазон)")
    else:  # печатная точка: подставляем то, что SatMaster вычислил сам
        transponder["ibo_total_db"] = report.number(UPLINK, "Transponder input back-off (total)")
        transponder["c_over_im_db"] = report.number(SATELLITE, "C/IM")
    # SatMaster печатает конечное C/IM и для одной несущей: у импортируемого отчёта оно считается по тому же закону
    transponder["c_over_im_for_lone_carrier"] = True
    if not report.is_auto(SATELLITE, "Carriers per transponder"):
        transponder["carriers"] = int(report.number(SATELLITE, "Carriers per transponder"))
    else:
        notes.append("Число несущих на транспондер у SatMaster AUTO: у нас оно определяется по занятой полосе")

    carrier = {
        "standard": standard,
        "modulation": modulation,
        "fec_rate": fec,
        "required_es_n0_db": report.number(CARRIER, "Required Es/No"),
        # скорость в отчёте задана одной из величин: информационная или символьная
        **(
            {"symbol_rate_msps": report.number(CARRIER, "Symbol rate")}
            if report.has(CARRIER, "Symbol rate")
            else {"information_rate_mbps": report.number(CARRIER, "Information rate")}
        ),
        "overhead_pct": report.number(CARRIER, "Information rate overhead"),
        "spreading_gain_db": report.number(CARRIER, "Spreading gain"),
        "roll_off": report.number(CARRIER, "(1 + Roll off factor)") - 1.0,
        "spacing_factor": report.number(CARRIER, "Carrier spacing factor"),
        "allocation_step_mhz": report.number(CARRIER, "Bandwidth allocation step size"),
        "implementation_loss_db": report.number(CARRIER, "Implementation loss"),
        "system_margin_db": report.number(CARRIER, "System margin"),
        **({"pilots": True} if pilots else {}),
    }
    longitude = _coordinate(report.cell(SATELLITE, "Satellite longitude"))
    # доступность в отчёте — общая (делит SatMaster) или своя у каждой линии
    per_link = report.has(INPUTS, "Availability (average year)")
    overall = (
        report.number(INPUTS, "Availability (average year)") * report.number(INPUTS, "Availability (average year)", 1) / 100.0
        if per_link
        else report.number(INPUTS, "Overall availability (average year)")
    )
    availability: dict[str, float] = {}
    if own_availability:
        notes.append("Число несущих задано, мощность HPA — MIN: SatMaster берёт мощность из плана загрузки (1/N), доступность ищется")
    elif per_link:
        availability = {
            "uplink_pct": report.number(INPUTS, "Availability (average year)"),
            "downlink_pct": report.number(INPUTS, "Availability (average year)", 1),
        }
    else:
        if overall > MAX_OVERALL_AVAILABILITY_PCT:  # печатная погода от доступности не зависит, но запрос должен пройти проверку
            notes.append(f"Общая доступность отчёта {overall:g} % выше {MAX_OVERALL_AVAILABILITY_PCT} %: в запросе она ограничена")
        availability = {"overall_pct": min(overall, MAX_OVERALL_AVAILABILITY_PCT)}
    request = BudgetRequest.model_validate(
        {
            "uplink": uplink,
            "downlink": downlink,
            "satellite": {"longitude_deg": longitude, "transponder": transponder},
            "carrier": carrier,
            "availability": availability,
            "rainfall_map": rainfall_map,
        }
    )
    return request, notes


# --- the weather printed in the report -------------------------------------------------------------------------------


class PrintedWeather:
    """A propagation model that returns the attenuations printed in the report (columns Clear, Rain Up, Rain Dn)."""

    def __init__(self, report: SatmasterReport) -> None:
        def column(section: str, case: int) -> PathLoss:
            def value(label: str) -> float:
                return report.number(section, label, case)

            total = value("Total attenuation (gas-rain-cloud-scintillation)")
            gas = value("Atmospheric absorption")
            return PathLoss(
                fspl_db=0.0,
                # В ясном небе всё затухание — газовое; SatMaster печатает его в двух строках с разным округлением (0.14 / 0.15)
                gaseous_db=total if value("Rain attenuation") == 0 and value("Cloud attenuation") == 0 else gas,
                rain_db=value("Rain attenuation"),
                atmospheric_total_db=value("Total attenuation (gas-rain-cloud-scintillation)"),
                cloud_db=value("Cloud attenuation"),
                scintillation_db=value("Tropospheric scintillation"),
            )

        self._up_faded, self._up_clear = column(UPLINK, 1), column(UPLINK, 0)
        self._down_faded, self._down_clear = column(DOWNLINK, 2), column(DOWNLINK, 0)
        self._up_ghz = report.number(INPUTS, "Frequency", 0)
        self._xpd_up = report.number(GENERAL, "XPD during rain", 0)
        self._xpd_down = report.number(GENERAL, "XPD during rain", 1)

    def _is_uplink(self, frequency: Frequency) -> bool:
        return abs(frequency.ghz - self._up_ghz) < 1e-9

    def path_loss(
        self, frequency: Frequency, geometry: LinkGeometry, site: GroundLocation, conditions: PropagationConditions, antenna: Antenna
    ) -> PathLoss:
        return self._up_faded if self._is_uplink(frequency) else self._down_faded

    def clear_sky_loss(
        self, frequency: Frequency, geometry: LinkGeometry, site: GroundLocation, conditions: PropagationConditions, antenna: Antenna
    ) -> PathLoss:
        return self._up_clear if self._is_uplink(frequency) else self._down_clear

    def topographic_altitude_m(self, latitude_deg: float, longitude_deg: float) -> float:
        return 0.0

    def surface_temperature_k(self, site: GroundLocation) -> float:
        return FALLBACK_RAIN_TEMPERATURE_K

    def rain_cross_polar_discrimination_db(
        self, frequency: Frequency, geometry: LinkGeometry, conditions: PropagationConditions, rain_attenuation_db: float
    ) -> float:
        return self._xpd_up if self._is_uplink(frequency) else self._xpd_down


# --- the comparison ---------------------------------------------------------------------------------------------------

Weather = Literal["printed", "itu", "sized"]

# Расхождение введённой интенсивности дождя с картой P.837-6, с которого она считается введённой вручную (карты совпадают с SatMaster
# до 0.1 мм/ч: 35.8, 9.0, 28.5, 11.8, 12.0)
TYPED_RAIN_RATE_TOLERANCE = 0.02


class ReportRainModel(ItuPropagationModel):
    """
    The ITU-R model with the rain rate R0.01 that the report has for each station: SatMaster lets the user type it instead of
    the map ("Rain zone or mm/h"). Used only to repeat a report; the budget itself takes the rain from the maps.
    """

    def __init__(self, rainfall_map_version: int, rain_rate_by_site: dict[tuple[float, float], float]) -> None:
        super().__init__(rainfall_map_version)
        self._rain_rate_by_site = rain_rate_by_site

    def _rain_rate_001(self, site: GroundLocation) -> float | None:
        return self._rain_rate_by_site.get((site.latitude_deg, site.longitude_deg), super()._rain_rate_001(site))


def typed_rain_rates(report: SatmasterReport, rainfall_map_version: int) -> dict[tuple[float, float], float]:
    """R0.01 of the report for the stations where it differs from the map (typed by the user), by (latitude, longitude)."""
    typed: dict[tuple[float, float], float] = {}
    model = ItuPropagationModel(rainfall_map_version)
    for column in (0, 1):
        try:
            reported = report.number(INPUTS, "Rain zone or mm/h", column)
        except ReportError:
            continue  # зона буквой, а не числом
        lat = _coordinate(report.cell(INPUTS, "Site latitude", column))
        lon = _coordinate(report.cell(INPUTS, "Site longitude", column))
        altitude = report.number(INPUTS, "Site altitude", column) * 1000.0
        mapped = model._rain_rate_001(GroundLocation(lat, lon, Distance(altitude)))
        if mapped is not None and abs(reported - mapped) > TYPED_RAIN_RATE_TOLERANCE * mapped:
            typed[(lat, lon)] = reported
    return typed


@dataclass(frozen=True)
class RowComparison:
    section: str
    label: str
    column: str
    reported: float
    ours: float | None
    tolerance: float
    known: str = ""  # причина расхождения, которое мы осознанно не воспроизводим

    @property
    def difference(self) -> float | None:
        return None if self.ours is None else self.ours - self.reported

    @property
    def ok(self) -> bool:
        return self.ours is not None and abs(self.ours - self.reported) <= self.tolerance


@dataclass
class Comparison:
    weather: Weather
    rows: list[RowComparison] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    response: BudgetResponse | None = None
    request: BudgetRequest | None = None  # входные данные отчёта как запрос (без подстановок режима сравнения)

    @property
    def mismatches(self) -> list[RowComparison]:
        """Rows outside the tolerance that have no known reason."""
        return [r for r in self.rows if not r.ok and not r.known]

    @property
    def known_differences(self) -> list[RowComparison]:
        return [r for r in self.rows if not r.ok and r.known]


CASES = ("Clear", "Rain Up", "Rain Dn")
LEGS = ("Up", "Down")

# (section, label of the row, where our value is, tolerance when the printed weather is used (rounding of the print),
# tolerance when our own weather / sizing is used (the models differ))
Spec = tuple[str, str, str, float, float]

# значения вне случаев: путь в ответе
SINGLE_ROWS: tuple[Spec, ...] = (
    (SATURATION, "Gain 1m^2", "saturation.gain_1m2_db", 0.01, 0.01),
    (SATURATION, "Uplink C/No", "saturation.uplink_c_over_no_dbhz", 0.02, 0.05),
    (SATURATION, "Downlink C/No", "saturation.downlink_c_over_no_dbhz", 0.05, 0.1),
    (SATURATION, "Total C/No", "saturation.total_c_over_no_dbhz", 0.05, 0.1),
    (SATURATION, "Uplink EIRP for saturation", "saturation.uplink_eirp_for_saturation_dbw", 0.015, 0.05),
    (POWER, "Antenna feed flange power per carrier", "station_power.flange_power_dbw", 0.02, 0.15),
    (POWER, "Total HPA power required", "station_power.hpa_power_dbw", 0.02, 0.15),
    (SPACE, "Symbol rate", "space_segment.symbol_rate_msps", 0.001, 0.001),
    (SPACE, "Transmit rate", "space_segment.transmit_rate_mbps", 0.002, 0.002),
    (SPACE, "Occupied bandwidth", "space_segment.occupied_bandwidth_mhz", 0.001, 0.001),
    (SPACE, "Allocated transponder bandwidth", "space_segment.allocated_bandwidth_mhz", 0.0001, 0.0001),
    (SPACE, "Percentage transponder bandwidth used", "space_segment.bandwidth_used_pct", 0.05, 0.05),
    (SPACE, "Used transponder power", "space_segment.used_power_dbw", 0.02, 0.15),
    (SPACE, "Percentage transponder power used", "space_segment.power_used_pct", 0.2, 3.0),
    (SPACE, "Max carriers / transponder", "space_segment.max_carriers", 0.05, 0.1),
    (SPACE, "Power equivalent bandwidth usage", "space_segment.power_equivalent_bandwidth_mhz", 0.08, 0.6),
)

# значения по линиям (колонки Up / Down): поле LegGeneralDto
LEG_ROWS: tuple[Spec, ...] = (
    (GENERAL, "Elevation", "elevation_deg", 0.05, 0.05),
    (GENERAL, "True azimuth", "azimuth_deg", 0.05, 0.05),
    # SatMaster считает на сфере: 0.02 % по дальности — 0.002 дБ потерь в свободном пространстве
    (GENERAL, "Path distance to satellite", "distance_km", 12.0, 12.0),
    (GENERAL, "XPD during rain", "xpd_rain_db", 0.01, 4.0),
    (GENERAL, "Antenna gain", "antenna_gain_dbi", 0.01, 0.01),
    (GENERAL, "Antenna efficiency", "antenna_efficiency_pct", 0.05, 0.05),
)

_ATTENUATION = 0.0101  # SatMaster печатает 0.14 и 0.15 для одного и того же затухания ясного неба

# значения по случаям (колонки Clear / Rain Up / Rain Dn): путь в CaseResultDto
CASE_ROWS: tuple[Spec, ...] = (
    (UPLINK, "Free space loss", "uplink.fspl_db", 0.02, 0.02),
    (UPLINK, "Antenna mispoint", "uplink.mispoint_db", 0.005, 0.005),
    (UPLINK, "Atmospheric absorption", "uplink.attenuation.gaseous_db", _ATTENUATION, 0.1),
    (UPLINK, "Tropospheric scintillation", "uplink.attenuation.scintillation_db", _ATTENUATION, 0.15),
    (UPLINK, "Cloud attenuation", "uplink.attenuation.cloud_db", _ATTENUATION, 0.1),
    (UPLINK, "Rain attenuation", "uplink.attenuation.rain_db", _ATTENUATION, 0.4),
    (UPLINK, "Total attenuation (gas-rain-cloud-scintillation)", "uplink.attenuation.total_db", _ATTENUATION, 0.4),
    (UPLINK, "Transmit EIRP", "uplink.eirp_dbw", 0.02, 0.1),
    (UPLINK, "Input back-off per carrier", "uplink.ibo_per_carrier_db", 0.02, 0.1),
    (UPLINK, "C/No (thermal)", "uplink.c_over_no_dbhz", 0.02, 0.15),
    (UPLINK, "C/ACI", "uplink.interference.adjacent_channel_db", 0.02, 0.1),
    (UPLINK, "C/ASI", "uplink.interference.adjacent_satellite_db", 0.02, 0.1),
    (UPLINK, "C/CCI", "uplink.interference.co_channel_db", 0.02, 0.1),
    (UPLINK, "C/IM", "uplink.interference.intermodulation_db", 0.02, 0.1),
    (UPLINK, "C/(N+I) [ = Es/(No+Io) ]", "uplink.c_over_ni_db", 0.05, 0.15),
    (DOWNLINK, "Free space loss", "downlink.fspl_db", 0.02, 0.02),
    (DOWNLINK, "Antenna mispoint", "downlink.mispoint_db", 0.005, 0.005),
    (DOWNLINK, "Atmospheric absorption", "downlink.attenuation.gaseous_db", _ATTENUATION, 0.1),
    (DOWNLINK, "Tropospheric scintillation", "downlink.attenuation.scintillation_db", _ATTENUATION, 0.15),
    (DOWNLINK, "Cloud attenuation", "downlink.attenuation.cloud_db", _ATTENUATION, 0.1),
    (DOWNLINK, "Rain attenuation", "downlink.attenuation.rain_db", _ATTENUATION, 0.4),
    (DOWNLINK, "Total attenuation (gas-rain-cloud-scintillation)", "downlink.attenuation.total_db", _ATTENUATION, 0.4),
    (DOWNLINK, "Output back-off per carrier", "downlink.obo_per_carrier_db", 0.02, 0.1),
    (DOWNLINK, "Satellite EIRP per carrier", "downlink.eirp_per_carrier_dbw", 0.02, 0.1),
    (DOWNLINK, "Noise increase due to precipitation", "downlink.noise_increase_db", 0.05, 0.15),
    (DOWNLINK, "Downlink degradation (DND)", "downlink.degradation_db", 0.03, 0.3),
    (DOWNLINK, "Total system noise", "downlink.system_noise_k", 3.0, 8.0),
    (DOWNLINK, "Figure of merit (G/T)", "downlink.g_over_t_db_k", 0.05, 0.15),
    (DOWNLINK, "C/No (thermal)", "downlink.c_over_no_dbhz", 0.06, 0.2),
    (DOWNLINK, "C/ACI", "downlink.interference.adjacent_channel_db", 0.02, 0.1),
    (DOWNLINK, "C/ASI", "downlink.interference.adjacent_satellite_db", 0.02, 0.1),
    (DOWNLINK, "C/CCI", "downlink.interference.co_channel_db", 0.02, 0.1),
    (DOWNLINK, "C/IM", "downlink.interference.intermodulation_db", 0.02, 0.1),
    (DOWNLINK, "C/(N+I) [ = Es/(No+Io) ]", "downlink.c_over_ni_db", 0.06, 0.2),
    (TOTALS, "C/No (thermal)", "end_to_end.c_over_no_dbhz", 0.06, 0.2),
    (TOTALS, "C/I (total)", "end_to_end.c_over_i_db", 0.06, 0.2),
    (TOTALS, "C/(N+I) [ = Es/(No+Io) ]", "end_to_end.c_over_ni_db", 0.06, 0.2),
    (TOTALS, "Net Es/(No+Io)", "end_to_end.net_es_over_nio_db", 0.06, 0.2),
    (TOTALS, "Required Es/(No+Io)", "end_to_end.required_es_over_nio_db", 0.01, 0.01),
    (TOTALS, "Excess margin", "end_to_end.excess_margin_db", 0.06, 0.2),
    (DENSITY, "Flange transmit (up)", "eirp_density.flange_transmit_dbw_hz", 0.02, 0.15),
    (DENSITY, "Satellite (down)", "eirp_density.satellite_dbw_hz", 0.02, 0.15),
    (DENSITY, "Flange receive (down)", "eirp_density.flange_receive_dbw_hz", 0.05, 0.3),
)

# ватты сравниваем с относительным допуском: 0.01 % (округление печати) / 3.5 % (≈ 0.15 дБ)
WATTS_TOLERANCE = (0.0001, 0.035)


def _resolve(root: object, path: str) -> float | None:
    value: Any = root
    for part in path.split("."):
        value = getattr(value, part)
    if value is None or not math.isfinite(float(value)):
        return None
    return float(value)


def _known_difference(section: str, label: str, column: str, printed: bool) -> str:
    for rule_section, rule_label, columns, reason, in_printed in KNOWN_DIFFERENCES:
        if (section, label) == (rule_section, rule_label) and (columns is None or column in columns) and (in_printed or not printed):
            return reason
    return ""


# Несущая ниже рабочей точки транспондера (одна несущая, мощность MIN, занята не вся мощность): SatMaster печатает IBO на
# несущую на 0.04 дБ больше разности EIRP насыщения и EIRP несущей (отчёт 92: 3.73 при 75.53 − 71.84 = 3.69), а за ним
# и C/ACI, C/ASI, C/CCI uplink; формулы по одному отчёту не восстановить, на запас это влияет меньше 0.02 дБ
_BELOW_POINT_ROWS = ("Input back-off per carrier", "C/ACI", "C/ASI", "C/CCI")
_BELOW_POINT_NOTE = (
    "Несущая ниже рабочей точки транспондера: SatMaster печатает IBO на несущую на 0.04 дБ больше, чем EIRP насыщения минус "
    "EIRP несущей (отчёт 92), отсюда и C/I uplink; на запас — меньше 0.02 дБ"
)


def _below_operating_point(report: SatmasterReport) -> bool:
    """The carrier of the report stands below the operating point of the transponder in clear sky (not a loading plan)."""
    rows = ("Input back-off per carrier", "Transponder input back-off (total)")
    if is_loading_plan(report) or not all(report.has(UPLINK, row) for row in rows):
        return False
    gap = report.number(UPLINK, rows[0]) - report.number(UPLINK, rows[1])
    return gap > 0.005


def _comparison_rows(report: SatmasterReport, response: BudgetResponse, weather: Weather) -> list[RowComparison]:
    printed = weather == "printed"
    rows: list[RowComparison] = []
    below_point = _below_operating_point(report)

    def add(spec: Spec, column: str, index: int, root: object, path: str) -> None:
        section, label, _, printed_tolerance, model_tolerance = spec
        try:
            reported = report.number(section, label, index)
        except ReportError:
            return  # у этой версии отчёта такой строки нет
        rows.append(
            RowComparison(
                section, label, column, reported, _resolve(root, path),
                printed_tolerance if printed else model_tolerance,
                _known_difference(section, label, column, printed)
                or (_BELOW_POINT_NOTE if below_point and section == UPLINK and label in _BELOW_POINT_ROWS else ""),
            )
        )

    for spec in SINGLE_ROWS:
        add(spec, "", 0, response, spec[2])
    for index, (leg, general) in enumerate(zip(LEGS, (response.uplink_general, response.downlink_general), strict=True)):
        for spec in LEG_ROWS:
            add(spec, leg, index, general, spec[2])
    for index, name in enumerate(CASES):
        case = next(c for c in response.cases if c.name == name)
        for spec in CASE_ROWS:
            add(spec, name, index, case, spec[2])
    if not printed:  # шум антенны в «printed» — исходное число отчёта; иначе сравниваем нашу модель AUTO
        rows.append(
            RowComparison(INPUTS, "Antenna noise", "Down", report.number(INPUTS, "Antenna noise", 1), response.derived.antenna_noise_k, 2.0)
        )
    watts = report.number(POWER, "Required HPA power")
    rows.append(
        RowComparison(
            POWER, "Required HPA power", "", watts, response.station_power.hpa_power_w, watts * WATTS_TOLERANCE[0 if printed else 1]
        )
    )
    if weather == "sized":  # доля доступности найдена программой — сравниваем с долей SatMaster
        for index, (leg, general) in enumerate(zip(LEGS, (response.uplink_general, response.downlink_general), strict=True)):
            reported = report.number(GENERAL, "Availability (average year)", index)
            rows.append(RowComparison(GENERAL, "Availability (average year)", leg, reported, general.availability_pct, 0.01))
    return rows


def compare(report: SatmasterReport, weather: Weather = "printed", rainfall_map: str = "ITU-R P.837-6") -> Comparison:
    """
    Recalculate the report with our budget and compare every printed result.
      printed: SatMaster's own attenuations, XPD, HPA power and availability split are taken as they are, so only the
               formulas of the budget are compared (the tolerance is the rounding of the printed values);
      itu:     our ITU-R weather (P.837-6 like SatMaster) with SatMaster's availability split, the uplink power is
               sized (the MIN of the report): the difference is the propagation models;
      sized:   as `itu`, and the availability split is found by the program too: the whole program against SatMaster.
    """
    request, notes = request_from_report(
        report,
        rainfall_map=rainfall_map,
        own_antenna_noise=weather != "printed",
        report_rain_temperature=weather != "sized",
        own_backoff=weather != "printed",
        own_availability=weather != "printed" and is_loading_plan(report),
    )
    plan = weather != "printed" and is_loading_plan(report)
    typed_overall = (
        report.number(INPUTS, "Overall availability (average year)")
        if report.has(INPUTS, "Overall availability (average year)")
        else request.availability.overall_pct or 0.0
    )
    if not plan and weather != "printed" and typed_overall > MAX_OVERALL_AVAILABILITY_PCT:
        raise ReportError(
            f"The overall availability of the report is above {MAX_OVERALL_AVAILABILITY_PCT} %, outside the ITU-R P.618 range: "
            "compare it with the printed weather"
        )
    base_request = request.model_copy(deep=True)
    split = (report.number(GENERAL, "Availability (average year)", 0), report.number(GENERAL, "Availability (average year)", 1))
    if plan:
        pass  # доступность и её разбиение ищет программа (план загрузки)
    elif weather == "itu" and max(split) > MAX_MODEL_AVAILABILITY_PCT:
        notes.append(
            f"Доля доступности SatMaster ({split[0]} / {split[1]} %) выходит за область ITU-R P.618 (до "
            f"{MAX_MODEL_AVAILABILITY_PCT} %): делим доступность сами"
        )
    elif weather == "itu":
        request.availability.uplink_pct = split[0]
    if any(report.number(TOTALS, "Excess margin", i) < -0.005 for i in range(3)):
        notes.append(
            "В отчёте SatMaster запас отрицателен: связь не замыкается, подбор остановился на мощности, которую даёт "
            "транспондер (100 %). Доли доступности в таком отчёте произвольны, поэтому погодные строки могут расходиться"
        )
    factory: Callable[[int], BudgetPropagation]
    if weather == "printed":
        request.uplink.hpa_power_w = report.number(POWER, "Required HPA power")
        # Доли доступности печатной погоды не обязаны укладываться в проверку разбиения (SatMaster уходит до 99.9999 %)
        assert request.availability.overall_pct is not None
        total_unavailability = 100.0 - request.availability.overall_pct
        request.availability.uplink_pct = 100.0 - max(0.0011, min(100.0 - split[0], 0.99 * total_unavailability))
        printed_weather = PrintedWeather(report)
        factory = lambda _version: printed_weather  # noqa: E731
    else:
        typed = typed_rain_rates(report, 6 if rainfall_map == "ITU-R P.837-6" else 7)
        if typed:
            notes.append(
                "Интенсивность дождя R0.01 введена в SatMaster вручную (" + ", ".join(f"{v:g} мм/ч" for v in typed.values()) + "), а не взята "
                "с карты: в расчёт подставлена введённая. Программа сама берёт дождь только с карт ITU-R по координатам"
            )
            version = 6 if rainfall_map == "ITU-R P.837-6" else 7
            factory = lambda _version: ReportRainModel(version, typed)  # noqa: E731
        else:
            factory = ItuPropagationModel
    use_case = CalculateCarrierBudget(factory, Dvbs2Catalog(), extended_catalog=Dvbs2xCatalog())
    response = use_case.execute(request)
    return Comparison(weather, _comparison_rows(report, response, weather), notes, response, base_request)


__all__ = [
    "Comparison",
    "PrintedWeather",
    "ReportError",
    "RowComparison",
    "SatmasterReport",
    "compare",
    "parse_report",
    "request_from_report",
]
