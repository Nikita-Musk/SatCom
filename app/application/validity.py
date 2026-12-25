"""
Where the result of the budget is on solid ground and where it is an extrapolation.

Several automatic values of the program are calibrated on the reports of SatMaster Pro (the amplifier characteristic and its
intermodulation, the antenna noise, the rain temperature): they were checked inside a range of frequencies, elevations and
back-offs and beyond it they are extrapolated. SatMaster says nothing about that; the program does: each note tells what is
assumed and what to enter to remove the assumption.
"""
import math
from dataclasses import dataclass
from typing import Literal

from app.application.auto_inputs import Assumption
from app.calculations.cn import combine_cn_db
from app.calculations.cnc import (
    CNC_BASE_DEGRADATION_DB,
    CNC_MAX_DELAY_MS,
    CNC_MAX_LEVEL_RATIO_DB,
    CNC_MAX_SYMBOL_RATE_RATIO,
    CNC_MIN_DELAY_MS,
    CNC_SLOPE_DB_PER_DB,
)
from app.calculations.constants import C_OVER_IM_BY_IBO, C_OVER_IM_KU_BY_IBO, C_OVER_IM_MEASURED, GROUND_NOISE_AT_ZERO_EFFICIENCY_K
from app.calculations.multi_carrier import c_over_im_at_ibo_db
from app.calculations.station_typical import measured_hpa_output_backoff_db
from app.domain.adjacent_satellite import NOMINAL_ORBITAL_SPACING_DEG, AdjacentSatellite, assess, combined_density_dbhz
from app.domain.carrier_budget import BudgetResult, CarrierBudget

Severity = Literal["info", "warning"]

# Диапазоны, в которых автоматические значения проверены по отчётам SatMaster (83 отчёта); за ними — экстраполяция
VERIFIED_FREQUENCY_GHZ = ((3.4, 7.1), (10.7, 17.4))  # C и Ku (до 17.3 ГГц проверено)
VERIFIED_ELEVATION_DEG = 10.0  # самый низкий угол места в отчётах — 11.6°
VERIFIED_OBO_DB = (1.0, 5.0)  # выходной back-off, при котором характеристика усилителя измерена у SatMaster (точки 1 / 3 / 5 дБ)
EXTRAPOLATION_MARGIN_DB = 1.5  # небольшой выход за край (рабочая точка до OBO 6 дБ) за предупреждение не считается
VERIFIED_EFFICIENCY = (0.03, 0.70)  # КПД антенны, по которому подогнан шум антенны (3.5…65 %)
CO_CHANNEL_RAIN_ATTENUATION_DB = 5.0  # с такого дождя SatMaster заметно снижает C/CCI своей XPD (до 0.8 дБ при угле места 17°)
CO_CHANNEL_RAIN_ELEVATION_DEG = 30.0
# Разница между C/IM транспондера, постоянным в дожде на uplink (SatMaster), и падающим вместе с несущей (ETSI TR 102 376-1, пример 7.2.5)
IM_RAIN_EFFECT_NOTE_DB = 0.3
IM_RAIN_EFFECT_WARNING_DB = 1.0
# То же для одной несущей: SatMaster считает ей конечное C/IM по закону усилителя, здесь его нет (если не включена опция)
LONE_CARRIER_IM_EFFECT_NOTE_DB = 0.3
LONE_CARRIER_IM_EFFECT_WARNING_DB = 1.0


# Типовая плотность Csat/ASIo (SatMaster, методика) и на сколько дБ расчёт по диаграмме антенны должен от неё отличаться, чтобы это сказать
TYPICAL_ASI_NOTE_DB = 3.0

# Код пояснения «требуемый Es/No недостижим ни при какой мощности uplink»: по нему сеть отсеивает такой ModCod
UNREACHABLE_NOTE_CODE = "link.unreachable"

# Сколько главных слагаемых шума называть в пояснении, почему требуемый Es/No недостижим
UNREACHABLE_TERMS_SHOWN = 3


@dataclass(frozen=True)
class ValidityNote:
    code: str
    severity: Severity
    message: str


def _outside(value: float, low: float, high: float) -> bool:
    return value < low or value > high


def _unreachable_note(result: BudgetResult) -> ValidityNote:
    """Why no uplink power reaches the required Es/No: the noise terms of the worst rain situation, largest first."""
    case = min((result.case("Rain Up"), result.case("Rain Dn")), key=lambda c: c.end_to_end.excess_margin_db)
    end = case.end_to_end
    interference = end.interference
    terms = (
        ("тепловой шум uplink (C/N)", case.uplink.c_over_n_db),
        ("тепловой шум downlink (C/N)", case.downlink.c_over_n_db),
        ("интермодуляция транспондера (C/IM)", interference.intermodulation_db),
        ("соседние спутники (C/ASI)", interference.adjacent_satellite_db),
        ("совместно-канальная помеха (C/CCI)", interference.co_channel_db),
        ("соседние каналы (C/ACI)", interference.adjacent_channel_db),
        ("кросс-поляризация (C/XPI)", interference.cross_polar_db),
    )
    weights = [(name, value, 10 ** (-value / 10)) for name, value in terms if math.isfinite(value)]
    total = sum(w for _, _, w in weights)
    largest = sorted(weights, key=lambda t: t[2], reverse=True)[:UNREACHABLE_TERMS_SHOWN]
    shown = "; ".join(f"{name} {value:.1f} дБ ({weight / total * 100:.0f} % шума)" for name, value, weight in largest)
    needed = end.required_es_over_nio_db + end.implementation_loss_db + end.system_margin_db
    return ValidityNote(
        UNREACHABLE_NOTE_CODE,
        "warning",
        f"Требуемое C/(N+I) {needed:.2f} дБ (Es/No {end.required_es_over_nio_db:.2f} + запас системы {end.system_margin_db:.1f} "
        f"+ потери реализации {end.implementation_loss_db:.1f}) при этой доступности не достигается ни при какой мощности uplink: "
        f"в худшем случае ({case.name}) сквозное C/(N+I) не выше {end.c_over_ni_db:.2f} дБ, помехи без теплового шума дают "
        f"{end.c_over_i_db:.2f} дБ. Больше всего шума: {shown}. Показан результат на мощности, дальше которой запас почти не растёт "
        "(или которую даёт транспондер); как в SatMaster, запас отрицателен. Что менять: ModCod ниже, глубже back-off транспондера "
        "(C/IM лучше; задайте IBO/OBO), антенну побольше, доступность ниже.",
    )


# Насколько дальше насыщения должна зайти несущая, чтобы о перегрузке было что сказать
OVERDRIVE_NOTE_DB = 0.05


def _overdrive_note(budget: CarrierBudget, result: BudgetResult) -> ValidityNote | None:
    """The carrier drives the transponder past saturation: what that power buys and what would have been enough."""
    clear, rain_up = result.case("Clear").uplink, result.case("Rain Up").uplink
    backoff = result.transponder_backoff
    saturation_ibo = backoff.ibo_db - backoff.obo_db  # IBO на несущую, при котором её выход достигает насыщения
    beyond = saturation_ibo - clear.ibo_per_carrier_db
    if beyond <= OVERDRIVE_NOTE_DB:
        return None
    hpa_w = result.station_power.hpa_power_w
    at_point_w = hpa_w * 10 ** (-(backoff.ibo_db - clear.ibo_per_carrier_db) / 10)
    at_saturation_w = hpa_w * 10 ** (-beyond / 10)
    fade = rain_up.ibo_per_carrier_db - clear.ibo_per_carrier_db
    rain = (
        f"замирание на uplink в Rain Up ({fade:.1f} дБ) этот избыток покрывает: транспондер и в дождь остаётся в насыщении"
        if fade <= beyond
        else f"замирание на uplink в Rain Up ({fade:.1f} дБ) больше этого избытка"
    )
    return ValidityNote(
        "transponder.overdriven",
        "warning",
        f"Несущая подаёт на вход транспондера на {beyond:.1f} дБ больше, чем нужно для его насыщения (IBO на несущую "
        f"{clear.ibo_per_carrier_db:.1f} дБ): выход транспондера выше насыщения ({budget.transponder.eirp_saturation_dbw:.1f} дБВт) не растёт, "
        f"поэтому в ясную погоду эта мощность запаса не добавляет; {rain}. Для рабочей точки транспондера (IBO {backoff.ibo_db:.2f} / "
        f"OBO {backoff.obo_db:.2f} дБ) хватает {at_point_w:.1f} Вт, для насыщения — {at_saturation_w:.1f} Вт вместо {hpa_w:.1f} Вт. "
        "Перегрузка транспондера даёт искажения и помехи соседним несущим; операторы её обычно не допускают. "
        "Если оператор задал другую рабочую точку, введите её IBO/OBO.",
    )


def _typical_asi_note(budget: CarrierBudget, keys: dict[str, Assumption]) -> ValidityNote | None:
    """The typical Csat/ASIo (100 dB·Hz, SatMaster's) against the two neighbours at ±2° with the pattern of the station antennas."""
    legs = [leg for leg in ("uplink", "downlink") if keys.get(f"{leg}.interference.adjacent_satellite") is not None and keys[f"{leg}.interference.adjacent_satellite"].source == "typical"]
    if not legs:
        return None
    sites = (budget.uplink.site, budget.downlink.site)
    own = budget.satellite_longitude_deg
    bandwidth = budget.transponder.bandwidth
    assessed = [
        assess(AdjacentSatellite(name="typical", longitude_deg=(own + sign * NOMINAL_ORBITAL_SPACING_DEG + 180.0) % 360.0 - 180.0, nominal=True), sites[0], sites[1], own, bandwidth)
        for sign in (-1, 1)
    ]
    calculated = {
        "uplink": combined_density_dbhz([a.uplink.density_dbhz for a in assessed]),
        "downlink": combined_density_dbhz([a.downlink.density_dbhz for a in assessed]),
    }
    typical = {leg: float(keys[f"{leg}.interference.adjacent_satellite"].value or 0.0) for leg in legs}
    off = {leg: calculated[leg] - typical[leg] for leg in legs if math.isfinite(calculated[leg])}
    worst = min(off.values(), default=0.0)
    if worst > -TYPICAL_ASI_NOTE_DB:
        return None
    shown = ", ".join(f"{leg} {calculated[leg]:.0f}" for leg in off)
    return ValidityNote(
        "interference.adjacent_satellite_typical",
        "warning" if worst <= -2 * TYPICAL_ASI_NOTE_DB else "info",
        f"Csat/ASIo взято типовым {next(iter(typical.values())):g} дБ·Гц, как у SatMaster (оно соответствует антенне около 2.4 м). Для ваших антенн два соседа на ±2° "
        f"по диаграмме S.580-6 дали бы {shown} дБ·Гц, то есть помех от соседних спутников больше примерно на {-worst:.0f} дБ и мощность HPA выше. "
        "Включите «считать двух типовых соседей на ±2° по диаграмме», перечислите соседей или введите Csat/ASIo по данным оператора.",
    )


def _cnc_notes(budget: CarrierBudget, result: BudgetResult) -> list[ValidityNote]:
    cnc = budget.carrier.carrier_in_carrier
    assert cnc is not None
    modulation = budget.carrier.modcod.modulation
    base = CNC_BASE_DEGRADATION_DB.get(modulation)
    clear = result.case("Clear").end_to_end
    level_text = (
        f"в ясную погоду r = {clear.cnc_level_ratio_db:+.2f} дБ, деградация {clear.cnc_degradation_db:.2f} дБ"
        if clear.cnc_level_ratio_db is not None and clear.cnc_degradation_db is not None
        else ""
    )
    notes = [
        ValidityNote(
            "carrier.cnc",
            "info",
            f"CnC (несущая в несущей, CDM-760): помеха — собственная несущая через loop-back не обрабатывающего спутника, "
            f"станция принимает её для подавления. Модем компенсирует её с остаточной деградацией Es/N0 "
            f"Δ(r) = Δ0 + {CNC_SLOPE_DB_PER_DB:g}·max(0, r) дБ, а не как обычная помеха C/I"
            + (f" (Δ0 = {base:g} дБ для {modulation}; {level_text}). " if base is not None else ". ")
            + "Δ0 — даташит CDM-760 при r = 0 дБ (деградация прибавляется к требуемому Es/N0 несущей — порогу ModCod или модема); "
            f"наклон {CNC_SLOPE_DB_PER_DB:g} дБ/дБ для r > 0 взят из даташита CDM-625A (+0.3 дБ при +10 дБ) и принят для CDM-760 "
            "как допущение — данных зависимости внутри ±7 дБ у CDM-760 нет; при r < 0 принято постоянное Δ0 (данных тоже нет).",
        )
    ]
    if not result.cnc_supported:
        notes.insert(
            0,
            ValidityNote(
                "carrier.cnc_unsupported",
                "warning",
                f"CnC не поддерживается: {'; '.join(result.cnc_unsupported_reasons)}. "
                f"Линия с CnC в таких условиях невозможна (CDM-760: r в пределах ±{CNC_MAX_LEVEL_RATIO_DB:g} дБ, отношение "
                f"символьных скоростей не более {CNC_MAX_SYMBOL_RATE_RATIO:g}:1, задержка loop-back {CNC_MIN_DELAY_MS:g}–{CNC_MAX_DELAY_MS:g} мс).",
            ),
        )
    return notes


def validity_notes(budget: CarrierBudget, result: BudgetResult, assumptions: tuple[Assumption, ...]) -> list[ValidityNote]:
    """The notes about the limits of the result, most important first."""
    notes: list[ValidityNote] = []
    keys = {a.key: a for a in assumptions}
    if budget.carrier.carrier_in_carrier is not None:
        notes.extend(_cnc_notes(budget, result))
    asi_note = _typical_asi_note(budget, keys)
    if asi_note is not None:
        notes.append(asi_note)

    if result.sizing_unreachable:
        notes.append(_unreachable_note(result))
    overdrive = _overdrive_note(budget, result)
    if overdrive is not None:
        notes.append(overdrive)

    # --- частоты и углы места ---
    for leg, site, geometry in (
        ("uplink", budget.uplink.site, budget.uplink_geometry),
        ("downlink", budget.downlink.site, budget.downlink_geometry),
    ):
        ghz = site.frequency.ghz
        if not any(low <= ghz <= high for low, high in VERIFIED_FREQUENCY_GHZ):
            notes.append(
                ValidityNote(
                    f"{leg}.frequency",
                    "warning",
                    f"Частота {leg} {ghz:g} ГГц вне диапазонов, где автоматические значения проверены по SatMaster "
                    "(C 3.4–7.1 и Ku 10.7–17.4 ГГц): шум антенны, типовые потери станции и характеристика усилителя там — экстраполяция. "
                    "Распространение по ITU-R считается во всём диапазоне.",
                )
            )
        if geometry.elevation.degrees < VERIFIED_ELEVATION_DEG:
            notes.append(
                ValidityNote(
                    f"{leg}.elevation",
                    "warning",
                    f"Угол места {leg} {geometry.elevation.degrees:.1f}° ниже 10°: модели ITU-R действуют от 5°, но дождь, сцинтилляция "
                    "и мёртвая зона у горизонта там неточны, а сверка с SatMaster проверена от 11.6°.",
                )
            )

    # --- характеристика усилителя транспондера и C/IM ---
    backoff = result.transponder_backoff
    kind = budget.transponder.kind.upper()
    if backoff.source == "modcod":
        notes.append(
            ValidityNote(
                "transponder.curve",
                "info",
                f"IBO {backoff.ibo_db:.1f} дБ / OBO {backoff.obo_db:.1f} дБ — рабочая точка по ModCod (замеры EBU для TWTA с одной несущей "
                "или таблица рекомендаций), а не данные вашего транспондера. Для точного расчёта задайте IBO и OBO.",
            )
        )
    elif backoff.source != "input":
        if _outside(backoff.obo_db, VERIFIED_OBO_DB[0] - EXTRAPOLATION_MARGIN_DB, VERIFIED_OBO_DB[1] + EXTRAPOLATION_MARGIN_DB):
            notes.append(
                ValidityNote(
                    "transponder.curve",
                    "warning",
                    f"Выходной back-off транспондера {backoff.obo_db:.1f} дБ дальше чем на 1.5 дБ за пределами 1–5 дБ, где характеристика усилителя {kind} взята из SatMaster: "
                    f"IBO {backoff.ibo_db:.1f} дБ получено экстраполяцией. Задайте IBO и OBO по данным оператора.",
                )
            )
        else:
            notes.append(
                ValidityNote(
                    "transponder.curve",
                    "info",
                    f"IBO {backoff.ibo_db:.1f} дБ при OBO {backoff.obo_db:.1f} дБ — характеристика усилителя {kind} по данным SatMaster Pro, "
                    "а не паспорт вашего транспондера. Для точного расчёта задайте IBO, OBO и C/IM по данным оператора.",
                )
            )
    # --- выходной back-off HPA станции для 16APSK и выше ---
    modcod = budget.carrier.modcod
    extra_db = measured_hpa_output_backoff_db(modcod.modulation, modcod.fec_rate)
    if budget.uplink.hpa_backoff_is_typical and extra_db > 0:
        notes.append(
            ValidityNote(
                "uplink.hpa_backoff_modcod",
                "info",
                f"Выходной back-off HPA станции взят типовым по методике ({budget.uplink.hpa_output_backoff_db:g} дБ), как у SatMaster, для любого ModCod. "
                f"{modcod.modulation} на TWTA обычно требует около {extra_db:.1f} дБ (замеры EBU, Technical Review 2007): с таким back-off мощность HPA "
                f"была бы {result.station_power.hpa_power_w * 10 ** (extra_db / 10):.1f} Вт вместо {result.station_power.hpa_power_w:.1f} Вт. "
                "Задайте HPA output back-off, чтобы учесть.",
            )
        )
    if backoff.source == "balanced":
        notes.append(
            ValidityNote(
                "transponder.balanced",
                "info",
                "PEB равен BW по построению: рабочая точка транспондера не задана, а подобрана так, чтобы доля мощности несущей равнялась доле её полосы "
                "(у одной несущей она берёт всю мощность транспондера), поэтому от антенн, скорости и ModCod PEB не зависит. В отчётах SatMaster PEB "
                "зависит от введённых IBO и OBO. Чтобы считать как он, снимите «Подбирать рабочую точку транспондера по линии» (тогда OBO 3 дБ и IBO по "
                "характеристике усилителя) или задайте IBO/OBO.",
            )
        )
    im = keys.get("transponder.c_over_im_db")
    if im is not None and im.value is not None and im.source in ("typical", "computed"):
        band = budget.transponder.c_over_im_band
        measured_types = C_OVER_IM_MEASURED.get(band or "", ())
        points = C_OVER_IM_KU_BY_IBO.get(kind) if band == "Ku" else None
        ibos = sorted(points or C_OVER_IM_BY_IBO.get(kind, {}))
        if ibos and backoff.ibo_db > ibos[-1]:
            notes.append(
                ValidityNote(
                    "transponder.c_over_im",
                    "warning",
                    f"C/IM транспондера взято при IBO {backoff.ibo_db:.1f} дБ глубже, чем проверено по SatMaster ({ibos[-1]:g} дБ для {kind}): "
                    "значение экстраполировано. Задайте C/IM по данным спутника.",
                )
            )
        if kind not in measured_types:
            where = f"в {band}-диапазоне" if band else "вне C и Ku"
            rule = "по закону C-диапазона (у TWTA и SSPA он одинаков в C и Ku, у LTWTA в Ku выше)"
            notes.append(
                ValidityNote(
                    "transponder.c_over_im_band",
                    "info",
                    f"C/IM {kind} {where} по отчётам SatMaster не проверено: взято {rule} — "
                    f"{result.case('Clear').downlink.interference.intermodulation_db:.2f} дБ. "
                    "Пришлите отчёт SatMaster с этим усилителем и диапазоном (C/IM AUTO), и закон будет снят точно.",
                )
            )

    # --- шум антенны ---
    if result.antenna_noise_is_automatic:
        efficiency = budget.downlink.site.efficiency
        if _outside(efficiency, *VERIFIED_EFFICIENCY):
            notes.append(
                ValidityNote(
                    "downlink.antenna_noise",
                    "warning",
                    f"Шум антенны рассчитан для КПД {efficiency * 100:.0f} % — вне 3–70 %, где закон {GROUND_NOISE_AT_ZERO_EFFICIENCY_K:g}·(1 − КПД) "
                    "проверен по SatMaster. Задайте шум антенны.",
                )
            )

    # --- известное расхождение с SatMaster ---
    has_co_channel = budget.frequency_reuse is None and budget.uplink.interference.co_channel_dbhz != float("inf")
    rain_up = result.case("Rain Up").uplink.attenuation.rain_db
    rain_down = result.case("Rain Dn").downlink.attenuation.rain_db
    heavy_rain = max(rain_up, rain_down) >= CO_CHANNEL_RAIN_ATTENUATION_DB
    low_elevation = min(budget.uplink_geometry.elevation.degrees, budget.downlink_geometry.elevation.degrees) < CO_CHANNEL_RAIN_ELEVATION_DEG
    if has_co_channel and heavy_rain and low_elevation:
        notes.append(
            ValidityNote(
                "interference.co_channel_rain",
                "info",
                "В сильный дождь при низком угле места SatMaster дополнительно снижает C/CCI своей XPD (до 0.8 дБ); здесь этого нет, "
                "поэтому запас в дождь может быть чуть выше, чем у SatMaster.",
            )
        )

    # --- интермодуляция транспондера в дождь на uplink ---
    unfaded, faded = result.case("Clear"), result.case("Rain Up")
    intermodulation = faded.end_to_end.interference.intermodulation_db
    fade_db = faded.uplink.attenuation.total_db - unfaded.uplink.attenuation.total_db
    shared = budget.transponder.carrier_count > 1  # у одной несущей нет других несущих, которые бы не замирали
    if shared and math.isfinite(intermodulation) and fade_db > 0 and not budget.transponder.c_over_im_falls_with_fade:
        end = faded.end_to_end
        interference = end.interference
        falling = combine_cn_db(
            end.c_over_n_db,
            interference.adjacent_channel_db,
            interference.adjacent_satellite_db,
            interference.co_channel_db,
            interference.cross_polar_db,
            intermodulation - fade_db,
        )
        effect_db = end.c_over_ni_db - falling
        if effect_db >= IM_RAIN_EFFECT_NOTE_DB:
            notes.append(
                ValidityNote(
                    "transponder.im_uplink_rain",
                    "warning" if effect_db >= IM_RAIN_EFFECT_WARNING_DB else "info",
                    f"В дождь на uplink (замирание {fade_db:.1f} дБ) C/IM транспондера принят постоянным ({intermodulation:.1f} дБ), как у SatMaster: "
                    "это верно, если все несущие транспондера замирают вместе. Если остальные несущие приходят с других станций и не замирают, "
                    f"C/IM падает вместе с вашей несущей, и запас в случае Rain Up ниже примерно на {effect_db:.1f} дБ (так считает, например, "
                    "пример ETSI TR 102 376-1, п. 7.2.5). Включите «C/IM падает с замиранием на uplink», чтобы считать так.",
                )
            )

    # --- одна несущая: C/IM как у SatMaster или без него ---
    transponder = budget.transponder
    clear = result.case("Clear").end_to_end
    if transponder.carrier_count <= 1 and transponder.c_over_im_db is None and not transponder.c_over_im_follows_back_off:
        law_db = c_over_im_at_ibo_db(backoff.ibo_db, transponder.kind.upper(), transponder.c_over_im_band)
        effect_db = clear.c_over_ni_db - combine_cn_db(clear.c_over_ni_db, law_db)
        if effect_db >= LONE_CARRIER_IM_EFFECT_NOTE_DB:
            notes.append(
                ValidityNote(
                    "transponder.lone_carrier_im",
                    "warning" if effect_db >= LONE_CARRIER_IM_EFFECT_WARNING_DB else "info",
                    "Одна несущая в транспондере: интермодуляции других несущих нет, её собственную нелинейность учитывает предел ModCod по IBO "
                    f"(замеры EBU). SatMaster считает и ей конечное C/IM по закону усилителя ({law_db:.1f} дБ при IBO {backoff.ibo_db:.1f} дБ) — "
                    f"у него запас в ясную погоду ниже примерно на {effect_db:.1f} дБ. Отметьте «C/IM и у одной несущей (как SatMaster)», чтобы считать так.",
                )
            )

    notes.sort(key=lambda n: (n.severity != "warning",))
    return notes
