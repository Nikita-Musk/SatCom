import math
from collections.abc import Callable
from dataclasses import replace
from typing import NamedTuple
from app.application.auto_inputs import (
    TYPICAL_ALLOCATION_STEP_MHZ,
    TYPICAL_ANTENNA_PATTERN,
    TYPICAL_HPA_TYPE,
    TYPICAL_POLARIZATION_TILT_DEG,
    TYPICAL_ROLL_OFF,
    TYPICAL_SATELLITE_XPD_DB,
    TYPICAL_STATION_XPD_DB,
    TYPICAL_SYSTEM_MARGIN_DB,
    TYPICAL_TRANSPONDER_TYPE,
    Assumption,
    AutoInputs,
)
from app.application.budget_run import BudgetRun, Mode
from app.application.budget_solver import BudgetSolver
from app.application.validity import validity_notes
from app.calculations.dvbs2x import DVBS2X_MODCODS, plframe_efficiency
from app.calculations.geometry import polarization_skew_deg
from app.calculations.transmitter import calculate_ibo_from_obo
from app.calculations.multi_carrier import (
    PLANNED_OBO_CEILING_DB,
    SHARED_TRANSPONDER_OBO_DB,
    c_over_im_at_ibo_db,
    fills_transponder,
)
from app.calculations.station_typical import (
    TYPICAL_ADJACENT_CHANNEL_DBHZ,
    TYPICAL_ADJACENT_SATELLITE_DBHZ,
    TYPICAL_HPA_C_OVER_IMO_DBHZ,
    direction_of,
    methodology_mispointing_loss_db,
    typical_antenna_efficiency,
    typical_co_channel_dbhz,
    typical_coupling_loss_db,
    typical_hpa_output_backoff_db,
    typical_lnb_noise_figure_db,
)
from app.calculations.station_losses import (
    BAND_RANGES_GHZ,
    band_of,
    mispointing_loss_db,
    typical_mispointing_loss_db,
)
from app.domain.adjacent_satellite import (
    AdjacentLegAssessment,
    AdjacentSatellite,
    AdjacentSatelliteAssessment,
    NOMINAL_ORBITAL_SPACING_DEG,
    assess,
    combined_density_dbhz,
)
from app.domain.antenna import Antenna
from app.domain.backoff import resolve_backoff
from app.domain.carrier_budget import (
    FrequencyReuse,
    Attenuation,
    AvailabilityTarget,
    BudgetPropagation,
    BudgetResult,
    CarrierBudget,
    CarrierInCarrierSpec,
    CarrierSpec,
    DownlinkCase,
    DownlinkSpec,
    EndToEndCase,
    InterferenceBreakdown,
    InterferenceDensities,
    LegGeneral,
    SpaceSegment,
    StationPower,
    StationSite,
    TransponderSpec,
    UplinkCase,
    UplinkSpec,
)
from app.domain.earth_station import GroundLocation
from app.domain.modem import Modem, ModemRepository
from app.domain.units import Distance, Frequency
from app.domain.waveform import Dvbs2xCatalog, ModCod, ModCodCatalog
from app.schemas.budget import (
    AdjacentLegDto,
    AdjacentSatelliteResult,
    AssumptionDto,
    ValidityNoteDto,
    AttenuationResult,
    BudgetRequest,
    BudgetResponse,
    CarrierParams,
    CaseResultDto,
    DerivedInputsDto,
    DownlinkParams,
    DownlinkCaseResult,
    EirpDensityResult,
    EndToEndResult,
    InterferenceDensityParams,
    InterferenceResult,
    LegGeneralDto,
    SaturationDto,
    SpaceSegmentDto,
    StationPowerDto,
    StationSiteParams,
    TransponderParams,
    UplinkCaseResult,
)

PropagationFactory = Callable[[int], BudgetPropagation]


def _r(value: float, digits: int = 2) -> float:
    return round(value, digits)


def _attenuation(a: Attenuation) -> AttenuationResult:
    return AttenuationResult(
        gaseous_db=_r(a.gaseous_db),
        scintillation_db=_r(a.scintillation_db),
        cloud_db=_r(a.cloud_db),
        rain_db=_r(a.rain_db),
        total_db=_r(a.total_db),
    )


def _finite(value: float, digits: int = 2) -> float | None:
    """Rounded value, or None for "not accounted for" (infinite C/I)."""
    return round(value, digits) if math.isfinite(value) else None


def _interference(i: InterferenceBreakdown) -> InterferenceResult:
    return InterferenceResult(
        adjacent_channel_db=_finite(i.adjacent_channel_db),
        adjacent_satellite_db=_finite(i.adjacent_satellite_db),
        co_channel_db=_finite(i.co_channel_db),
        intermodulation_db=_finite(i.intermodulation_db),
        cross_polar_db=_finite(i.cross_polar_db),
    )


class TransponderPoint(NamedTuple):
    """Transponder back-off and intermodulation as resolved from the request (None: not given / not accounted)."""

    ibo_db: float | None
    obo_db: float | None
    c_over_im_db: float | None
    balanced_share: float | None = None  # режим balanced: доля полосы несущей
    c_over_im_follows: bool = False  # C/IM по OBO в режиме balanced
    is_typical: bool = False  # IBO/OBO — типовая точка по умолчанию
    floor_at_modcod: bool = False  # balanced: не ближе к насыщению, чем точка для ModCod (одна несущая)
    floor_obo_db: float | None = None  # balanced: не ближе к насыщению, чем этот OBO (общий транспондер)
    obo_ceiling_db: float | None = None  # balanced: не глубже этого OBO
    carrier_count: int = 4  # число несущих в транспондере: от него зависит связь IBO ↔ OBO


class CalculateCarrierBudget:
    """
    Use case: the end-to-end budget of one carrier through a transponder.

    The uplink power is sized (minimal), or taken from a given EIRP or HPA power. The ITU-R model
    (and with it the version of the rain map) is created per request by the injected factory.
    """

    def __init__(
        self,
        propagation_factory: PropagationFactory,
        default_catalog: ModCodCatalog,
        modems: ModemRepository | None = None,
        extended_catalog: ModCodCatalog | None = None,
    ) -> None:
        self._propagation_factory = propagation_factory
        self._default_catalog = default_catalog
        self._modems = modems
        self._extended_catalog = extended_catalog or Dvbs2xCatalog()

    def execute(self, request: BudgetRequest) -> BudgetResponse:
        """The budget; with `solve_for` the quantity asked for is found as well."""
        request, plan = self._with_planned_load(request)
        if request.solve_for is not None:
            response = BudgetSolver(self).solve(request)
        else:
            response = self.response_of(self.run(request))
        if plan is not None:
            response.assumptions = [*plan, *response.assumptions]
        return response

    def _with_planned_load(self, request: BudgetRequest) -> tuple[BudgetRequest, list[AssumptionDto] | None]:
        """
        A typed number of carriers without the uplink power and without the availability is a LOADING PLAN, as in
        SatMaster: each of the N equal carriers takes 1/N of the transponder power, the uplink EIRP follows from the operating
        point (not from the margin), and the availability is the highest one that power allows. The request comes back with
        that EIRP (and with the fixed point of the methodology when no back-off is given).
        """
        tp, up = request.satellite.transponder, request.uplink
        if tp.carriers is None or up.eirp_dbw is not None or up.hpa_power_w is not None or request.availability.overall_pct is not None:
            return request, None
        planned = request.model_copy(deep=True)
        draft = planned.model_copy(deep=True)
        draft.uplink.eirp_dbw = 0.0
        draft.availability.overall_pct = 99.0
        budget, _, _ = self._build(draft)
        eirp = budget.planned_load_eirp_dbw()
        planned.uplink.eirp_dbw = eirp
        count = tp.carriers
        notes = [
            AssumptionDto(key="uplink.eirp_dbw", value=round(eirp, 2), unit="дБВт", source="computed"),
            AssumptionDto(
                key="transponder.load_plan",
                value=(
                    f"{count} равных несущих, каждая берёт {100 / count:.1f} % мощности транспондера: мощность uplink следует "
                    "из рабочей точки, а не из запаса; доступность — наибольшая при этой мощности"
                ),
                unit="",
                source="computed",
            ),
        ]
        return planned, notes

    def run(self, request: BudgetRequest) -> BudgetRun:
        """One calculation, ignoring `solve_for` (the solver calls this repeatedly)."""
        budget, assumptions, adjacent = self._build(request)
        up = request.uplink
        band = self._band_label(request)
        if up.eirp_dbw is None and up.hpa_power_w is None:
            return BudgetRun("sized", budget, budget.sized(), assumptions, adjacent, band)
        if up.eirp_dbw is not None:
            return self._evaluated("eirp", budget, up.eirp_dbw, assumptions, adjacent, band)
        assert up.hpa_power_w is not None
        return self._evaluated(
            "hpa_power", budget, budget.eirp_for_hpa_power_w(up.hpa_power_w), assumptions, adjacent, band
        )

    @staticmethod
    def _band_label(request: BudgetRequest) -> str | None:
        """The chosen band, else the band of the frequencies (both when they differ)."""
        if request.band is not None:
            return request.band
        names = [b for b in dict.fromkeys((band_of(request.uplink.site.frequency_ghz), band_of(request.downlink.site.frequency_ghz))) if b]
        return " / ".join(names) or None

    def response_of(self, run: BudgetRun) -> BudgetResponse:
        response = self._to_response(run.mode, run.budget, run.result)
        response.derived.band = run.band
        response.adjacent_satellites = [self._adjacent(a) for a in run.adjacent]
        response.validity = [
            ValidityNoteDto(code=n.code, severity=n.severity, message=n.message)
            for n in validity_notes(run.budget, run.result, run.assumptions)
        ]
        notes = list(run.assumptions)
        if run.result.antenna_noise_is_automatic:
            notes.append(Assumption("downlink.antenna_noise_temperature_k", _r(run.result.antenna_noise_k), "К", "computed"))
        response.assumptions = [
            AssumptionDto(key=n.key, value=n.value, unit=n.unit, source=n.source) for n in notes
        ]
        return response

    @staticmethod
    def _evaluated(
        mode: Mode,
        budget: CarrierBudget,
        eirp_dbw: float,
        assumptions: tuple[Assumption, ...],
        adjacent: tuple[AdjacentSatelliteAssessment, ...],
        band: str | None = None,
    ) -> BudgetRun:
        return BudgetRun(mode, budget, budget.evaluate(eirp_dbw, budget.balanced_split(eirp_dbw)), assumptions, adjacent, band)

    # --- DTO → domain -------------------------------------------------------------------

    def modcods_for(self, modem_id: int | None, standard: str | None = None) -> list[ModCod]:
        """ModCods available with the given modem, else of the chosen standard (DVB-S2 if None)."""
        return self._catalog(modem_id, standard).all()

    def _catalog(self, modem_id: int | None, standard: str | None = None) -> ModCodCatalog:
        if modem_id is None:
            return self._extended_catalog if standard == "DVB-S2X" else self._default_catalog
        modem = self._modems.get(modem_id) if self._modems else None
        if modem is None:
            raise ValueError(f"Modem with id {modem_id} not found")
        return modem

    @staticmethod
    def _site(
        p: StationSiteParams,
        leg: str,
        auto: AutoInputs,
        propagation: BudgetPropagation,
        band: str | None,
        satellite_longitude_deg: float,
    ) -> StationSite:
        """A station from the request; whatever is empty is chosen automatically and recorded."""
        altitude = (
            p.altitude_m
            if p.altitude_m is not None
            else auto.pick(
                f"{leg}.altitude_m",
                None,
                propagation.topographic_altitude_m(p.latitude_deg, p.longitude_deg),
                "м",
                "itu_map",
            )
        )
        direction = direction_of(leg)
        station_type = auto.pick_text(f"{leg}.station_type", p.station_type, "VSAT")
        efficiency = auto.pick(
            f"{leg}.antenna_efficiency",
            p.antenna_efficiency,
            typical_antenna_efficiency(p.antenna_diameter_m, p.frequency_ghz, direction, band),
        )
        return StationSite(
            location=GroundLocation(p.latitude_deg, p.longitude_deg, Distance(altitude)),
            frequency=Frequency.from_ghz(p.frequency_ghz),
            antenna=Antenna(Distance(p.antenna_diameter_m), efficiency),
            polarization_tilt_deg=CalculateCarrierBudget._polarization_tilt_deg(p, leg, auto, satellite_longitude_deg),
            antenna_gain_dbi=p.antenna_gain_dbi,
            coupling_loss_db=auto.pick(
                f"{leg}.coupling_loss_db", p.coupling_loss_db, typical_coupling_loss_db(station_type), "дБ"
            ),
            mispoint_loss_db=CalculateCarrierBudget._mispoint_loss_db(p, leg, auto, band),
            other_losses_db=auto.pick(f"{leg}.other_losses_db", p.other_losses_db, 0.0, "дБ", record=False),
        )

    @staticmethod
    def _polarization_tilt_deg(p: StationSiteParams, leg: str, auto: AutoInputs, satellite_longitude_deg: float) -> float:
        """Tilt of the wave at the station for the rain model: given, else from the named polarization and its skew."""
        key = f"{leg}.polarization_tilt_deg"
        if p.polarization_tilt_deg is not None or p.polarization is None:
            return auto.pick(key, p.polarization_tilt_deg, TYPICAL_POLARIZATION_TILT_DEG, "°")
        if p.polarization == "circular":
            return auto.pick(key, None, 45.0, "°", "computed")
        skew = polarization_skew_deg(p.latitude_deg, p.longitude_deg, satellite_longitude_deg)
        return auto.pick(key, None, skew if p.polarization == "horizontal" else 90.0 - skew, "°", "computed")

    @staticmethod
    def _bands(request: BudgetRequest, auto: AutoInputs) -> tuple[str | None, str | None]:
        """
        The band that picks the typical values (antenna gain, mispointing, LNB, interference) for the
        uplink and downlink station: the one the user chose — every frequency must lie in it — else the band of each
        frequency, which is recorded as an automatic choice.
        """
        up, down = request.uplink.site.frequency_ghz, request.downlink.site.frequency_ghz
        chosen = request.band
        if chosen is None:
            band_up, band_down = band_of(up), band_of(down)
            names = [b for b in dict.fromkeys((band_up, band_down)) if b is not None]
            if names:
                auto.note("band", " / ".join(names) + " (по частоте)", "", "computed")
            return band_up, band_down
        low, high = BAND_RANGES_GHZ[chosen]
        for leg, frequency in (("uplink", up), ("downlink", down)):
            if not low <= frequency <= high:
                raise ValueError(
                    f"The {leg} frequency {frequency:g} GHz is outside the {chosen}-band ({low:g}–{high:g} GHz): "
                    f"choose the other band or correct the frequency"
                )
        return chosen, chosen

    @staticmethod
    def _lnb(down: DownlinkParams, auto: AutoInputs, band: str | None) -> tuple[float | None, float | None]:
        """The given LNB, else the typical one for the band of the downlink (recorded as an automatic choice)."""
        if down.lnb_noise_figure_db is not None or down.lnb_temperature_k is not None:
            return down.lnb_noise_figure_db, down.lnb_temperature_k
        value = typical_lnb_noise_figure_db(down.site.frequency_ghz, band)
        return auto.pick("downlink.lnb_noise_figure_db", None, value, "дБ"), None

    @staticmethod
    def _overall_availability(request: BudgetRequest) -> float:
        value = request.availability.overall_pct
        if value is None:
            raise ValueError("The availability is AUTO (the unknown): it is found by the solver, a single calculation needs a value")
        return value

    @staticmethod
    def _transponder_backoff(
        tp: TransponderParams, auto: AutoInputs, carrier: CarrierSpec, rate_is_unknown: bool, band: str | None = None
    ) -> "TransponderPoint":
        """
        Back-off and C/IM of the transponder.

        A given IBO or OBO fixes the point (the other one follows from the amplifier characteristic).
        Otherwise (AUTO) it is the fixed point of the methodology, as SatMaster does with its AUTO IBO: a shared transponder OBO 3 dB
        with the input back-off of the amplifier characteristic, a lone carrier the point of its ModCod. With `balanced: true` the
        operating point is chosen from the loading of the transponder instead:
          * the carrier's power share equals its bandwidth share (a transponder that is neither short of power nor
            of bandwidth; a lone carrier owns all of the power: share 100 %), so the transponder's IBO follows the
            carrier's EIRP and the link closes at one point — this is how a balanced link is tuned in SatMaster;
          * not deeper than OBO 6 dB (the upper end of the typical range of a multi-carrier TWTA): a link that needs less power leaves the rest of
            the transponder power unused (PEB below BW);
          * not closer to saturation than the ModCod allows for a lone carrier (EBU Tech. Review 2007) or than the fixed point of the methodology for a shared transponder: a link that needs more power does
            not fit (PEB above BW) — the calculation is impossible;
          * the C/IM of a shared transponder follows the output back-off (third-order products); a lone carrier has none.
        Without the number of carriers it follows from the band: a carrier that takes the whole transponder is
        alone in it, a narrower one shares the transponder (while the rate itself is being searched for, one).
        """
        carriers = tp.carriers
        if carriers is None:
            alone = rate_is_unknown or fills_transponder(carrier.allocated_bandwidth_hz, tp.bandwidth_mhz * 1e6)
            carriers = 1 if alone else 2
            if not rate_is_unknown:
                auto.note(
                    "transponder.carriers",
                    "одна (несущая занимает весь транспондер)" if alone else "несколько (несущая уже транспондера)",
                    "",
                    "computed",
                )
        lone = carriers <= 1
        share_of_band = min(1.0, carrier.allocated_bandwidth_hz / (tp.bandwidth_mhz * 1e6))
        # Несущих: заданное число; иначе столько, сколько таких же уместилось бы в полосе транспондера (не меньше двух)
        count = 1 if lone else (tp.carriers if tp.carriers is not None else max(2, round(1 / share_of_band)))
        kind = tp.type or TYPICAL_TRANSPONDER_TYPE
        # C/IM по закону SatMaster — и у несущей, которая делит транспондер, и у единственной: SatMaster печатает конечное C/IM и
        # для одной несущей (её собственные искажения; отчёт 92: 15.81 дБ при IBO 3.63 у LTWTA в Ku, без него HPA на 0.8 дБ меньше).
        # Уточнение программы — у одной несущей интермодуляции других нет, её нелинейность учитывает предел ModCod по IBO
        # (замеры EBU) — включается явно: `c_over_im_for_lone_carrier: false`
        with_im = not lone or tp.c_over_im_for_lone_carrier is not False
        given = tp.ibo_total_db is not None or tp.obo_total_db is not None
        if given:
            ibo, obo = tp.ibo_total_db, tp.obo_total_db
            c_over_im = tp.c_over_im_db
            if c_over_im is None and with_im:
                reference_ibo = ibo if ibo is not None else calculate_ibo_from_obo(obo or 0.0, kind, count)
                c_over_im = auto.pick(
                    "transponder.c_over_im_db", None, c_over_im_at_ibo_db(reference_ibo, kind, band), "дБ", "computed"
                )
            return TransponderPoint(ibo, obo, c_over_im, carrier_count=count)

        if not tp.balanced:  # по умолчанию — фиксированная точка методики, как у SatMaster; подбор по линии включается явно
            if lone:
                # Одна несущая: точка её ModCod (IBO/OBO ищет сам бюджет); C/IM — по IBO этой точки, если он не задан
                c_over_im = tp.c_over_im_db
                if c_over_im is None and with_im:
                    point_ibo = resolve_backoff(kind, carrier.modcod, None, None, 1).ibo_db
                    c_over_im = auto.pick(
                        "transponder.c_over_im_db", None, c_over_im_at_ibo_db(point_ibo, kind, band), "дБ", "computed"
                    )
                return TransponderPoint(None, None, c_over_im, carrier_count=1)
            # Как у SatMaster: OBO 3 дБ вводится, IBO берётся по характеристике усилителя (AUTO)
            obo = auto.pick("transponder.obo_total_db", None, SHARED_TRANSPONDER_OBO_DB, "дБ")
            ibo = auto.pick(
                "transponder.ibo_total_db",
                None,
                calculate_ibo_from_obo(SHARED_TRANSPONDER_OBO_DB, kind, count),
                "дБ",
                "computed",
            )
            c_over_im = tp.c_over_im_db
            if c_over_im is None:
                c_over_im = auto.pick("transponder.c_over_im_db", None, c_over_im_at_ibo_db(ibo, kind, band), "дБ", "computed")
            return TransponderPoint(ibo, obo, c_over_im, is_typical=True, carrier_count=count)

        share = 1.0 if lone else share_of_band
        auto.note(
            "transponder.operating_point",
            (
                "одна несущая: вся мощность транспондера её (доля 100 %, PEB = полоса транспондера)"
                if lone
                else f"доля мощности несущей = доле полосы ({share * 100:.1f} %)"
            )
            + f"; точка следует за EIRP, не глубже OBO {PLANNED_OBO_CEILING_DB:g} дБ и не ближе к насыщению, чем "
            + ("допускает ModCod" if lone else f"фиксированная точка методики (OBO {SHARED_TRANSPONDER_OBO_DB:g} дБ)"),
            "",
            "computed",
        )
        follows = tp.c_over_im_db is None and with_im
        if follows:
            auto.note(
                "transponder.c_over_im_db",
                "по IBO, типу усилителя и диапазону, как у SatMaster Pro (LTWTA в C: 10.6 / 16.3 / 19.2 / 22.6 дБ при IBO 0 / 4.5 / 6.2 / 7.6 дБ; в Ku выше: 17.4 при IBO 4.5)",
                "",
                "typical",
            )
        return TransponderPoint(
            None,
            None,
            tp.c_over_im_db,
            share,
            follows,
            # Одна несущая — не ближе к насыщению, чем допускает её ModCod (замеры EBU); общий транспондер — не ближе
            # фиксированной точки методики: у нескольких несущих нелинейность уже в законе C/IM
            floor_at_modcod=lone,
            floor_obo_db=None if lone else SHARED_TRANSPONDER_OBO_DB,
            obo_ceiling_db=PLANNED_OBO_CEILING_DB,
            carrier_count=count,
        )

    @staticmethod
    def _mispoint_loss_db(p: StationSiteParams, leg: str, auto: AutoInputs, band: str | None) -> float:
        """The given loss, else the loss of the given pointing error, else the typical one for this antenna and band."""
        if p.mispoint_loss_db is not None:
            return p.mispoint_loss_db
        if p.pointing_error_deg is not None:
            loss = mispointing_loss_db(p.antenna_diameter_m, p.frequency_ghz, p.pointing_error_deg)
            auto.note(f"{leg}.mispoint_loss_db", round(loss, 3), "дБ", "computed")
            return loss
        direction = direction_of(leg)
        table = methodology_mispointing_loss_db(p.antenna_diameter_m, p.frequency_ghz, direction, band)
        loss = table if table is not None else typical_mispointing_loss_db(p.antenna_diameter_m, p.frequency_ghz)
        return auto.pick(f"{leg}.mispoint_loss_db", None, loss, "дБ")

    @staticmethod
    def _densities(
        p: InterferenceDensityParams | None,
        leg: str,
        auto: AutoInputs,
        neighbours_dbhz: list[float] | None = None,
        frequency_ghz: float = 0.0,
        reuse_modelled: bool = False,
        band: str | None = None,
        nominal_dbhz: list[float] | None = None,
    ) -> InterferenceDensities:
        """
        Interference densities. What is not given is the typical value of the methodology (adjacent channel 142 dB·Hz;
        cross-polar / co-channel 106 in Ku-band, 96 in C-band — not when the cross-polar reuse is modelled
        explicitly); adjacent satellites come from the listed neighbours, else from a typed density, else (on request, `typical_neighbours`)
        from the two typical neighbours at ±2° calculated with the antenna pattern, else the typical 100 dB·Hz of SatMaster Pro
        (`interference.none` leaves those out).
        """
        given_adjacent_channel = None if p is None else p.adjacent_channel_dbhz
        given_co_channel = None if p is None else p.co_channel_dbhz
        manual = None if p is None else p.adjacent_satellite_dbhz
        inf = math.inf
        if p is not None and p.none:
            auto.note(f"{leg}.interference", None, "дБ·Гц", "not_accounted")
            satellites = combined_density_dbhz(([] if manual is None else [manual]) + [d for d in neighbours_dbhz or [] if math.isfinite(d)])
            return InterferenceDensities(
                inf if given_adjacent_channel is None else given_adjacent_channel,
                satellites,
                inf if given_co_channel is None else given_co_channel,
            )

        adjacent_channel = auto.pick(
            f"{leg}.interference.adjacent_channel", given_adjacent_channel, TYPICAL_ADJACENT_CHANNEL_DBHZ, "дБ·Гц"
        )
        co_channel = inf
        if given_co_channel is not None:
            co_channel = given_co_channel
        elif reuse_modelled:
            auto.note(f"{leg}.interference.co_channel", None, "дБ·Гц", "not_accounted")  # заменено моделью повторного использования
        elif (typical := typical_co_channel_dbhz(frequency_ghz, band)) is not None:
            co_channel = auto.pick(f"{leg}.interference.co_channel", None, typical, "дБ·Гц")
        else:
            auto.note(f"{leg}.interference.co_channel", None, "дБ·Гц", "not_accounted")
        typical_neighbours: list[float] = []
        typical_density: list[float] = []
        if manual is None and not neighbours_dbhz:
            if nominal_dbhz is None:  # типовое значение методики и SatMaster Pro
                typical_density = [auto.pick(f"{leg}.interference.adjacent_satellite", None, TYPICAL_ADJACENT_SATELLITE_DBHZ, "дБ·Гц")]
            else:  # два типовых соседа по диаграмме антенны (по запросу)
                typical_neighbours = [d for d in nominal_dbhz if math.isfinite(d)]
                if typical_neighbours:
                    auto.note(
                        f"{leg}.interference.adjacent_satellite",
                        round(combined_density_dbhz(typical_neighbours), 2),
                        "дБ·Гц",
                        "computed",
                    )
                else:
                    auto.note(f"{leg}.interference.adjacent_satellite", None, "дБ·Гц", "not_accounted")
        # Соседние спутники из списка (или типовые) и введённая вручную плотность складываются как независимые помехи
        satellites = combined_density_dbhz(
            ([] if manual is None else [manual])
            + [d for d in neighbours_dbhz or [] if math.isfinite(d)]
            + typical_neighbours
            + typical_density
        )
        return InterferenceDensities(adjacent_channel, satellites, co_channel)

    @staticmethod
    def _adjacent_satellites(
        request: BudgetRequest, uplink_site: StationSite, downlink_site: StationSite, auto: AutoInputs
    ) -> tuple[AdjacentSatelliteAssessment, ...]:
        """Interference of the listed neighbours from the station antenna patterns (empty list: none)."""
        if not request.adjacent_satellites:
            return ()
        pattern = auto.pick_text("antenna_pattern", request.antenna_pattern, TYPICAL_ANTENNA_PATTERN)
        own_bandwidth = Frequency.from_mhz(request.satellite.transponder.bandwidth_mhz)
        result = []
        for index, p in enumerate(request.adjacent_satellites):
            key = f"adjacent_satellites[{index}]"
            neighbour = AdjacentSatellite(
                name=p.name or f"{abs(p.longitude_deg):g}°{'E' if p.longitude_deg >= 0 else 'W'}",
                longitude_deg=p.longitude_deg,
                power_offset_db=auto.pick(f"{key}.power_offset_db", p.power_offset_db, 0.0, "дБ"),
                bandwidth=None if p.bandwidth_mhz is None else Frequency.from_mhz(p.bandwidth_mhz),
                center_offset_hz=auto.pick(f"{key}.center_offset_mhz", p.center_offset_mhz, 0.0, "МГц", record=False) * 1e6,
                orthogonal_polarization=bool(p.orthogonal_polarization),
            )
            if p.bandwidth_mhz is None:
                auto.note(f"{key}.bandwidth_mhz", request.satellite.transponder.bandwidth_mhz, "МГц", "typical")
            result.append(assess(neighbour, uplink_site, downlink_site, request.satellite.longitude_deg, own_bandwidth, pattern))
        return tuple(result)

    @staticmethod
    def _needs_typical_neighbours(p: InterferenceDensityParams | None) -> bool:
        """A leg takes the typical neighbours unless interference is switched off or its density is typed."""
        return p is None or (not p.none and p.adjacent_satellite_dbhz is None)

    @staticmethod
    def _nominal_neighbours(
        request: BudgetRequest, uplink_site: StationSite, downlink_site: StationSite, auto: AutoInputs
    ) -> tuple[AdjacentSatelliteAssessment, ...]:
        """
        Two typical neighbours at the standard orbital spacing (±2°), of the same class as the wanted network (the
        same power and bandwidth, co-frequency, co-polar), when none are listed: their interference follows from the
        pattern of each station antenna (a small dish discriminates less than a large one) and from the bandwidth.
        """
        own = request.satellite.longitude_deg
        pattern = auto.pick_text("antenna_pattern", request.antenna_pattern, TYPICAL_ANTENNA_PATTERN)
        own_bandwidth = Frequency.from_mhz(request.satellite.transponder.bandwidth_mhz)
        result = []
        for sign in (-1, 1):
            longitude = (own + sign * NOMINAL_ORBITAL_SPACING_DEG + 180.0) % 360.0 - 180.0
            label = f"{'−' if sign < 0 else '+'}{NOMINAL_ORBITAL_SPACING_DEG:g}°".replace(".", ",")
            neighbour = AdjacentSatellite(name=f"{label} (типовой сосед)", longitude_deg=longitude, nominal=True)
            result.append(assess(neighbour, uplink_site, downlink_site, own, own_bandwidth, pattern))
        auto.note(
            "adjacent_satellites.typical",
            f"два соседа на ±{NOMINAL_ORBITAL_SPACING_DEG:g}° того же класса (мощность и полоса как у нашей сети), {pattern}",
            "",
            "typical",
        )
        return tuple(result)

    @staticmethod
    def _frequency_reuse(request: BudgetRequest, auto: AutoInputs) -> FrequencyReuse | None:
        reuse = request.frequency_reuse
        if reuse is None:
            return None
        return FrequencyReuse(
            station_xpd_db=auto.pick("frequency_reuse.station_xpd_db", reuse.station_xpd_db, TYPICAL_STATION_XPD_DB, "дБ"),
            satellite_xpd_db=auto.pick("frequency_reuse.satellite_xpd_db", reuse.satellite_xpd_db, TYPICAL_SATELLITE_XPD_DB, "дБ"),
        )

    @staticmethod
    def _adjacent(a: AdjacentSatelliteAssessment) -> AdjacentSatelliteResult:
        def leg(x: AdjacentLegAssessment) -> AdjacentLegDto:
            return AdjacentLegDto(
                visible=x.visible,
                separation_deg=_r(x.separation_deg, 3),
                discrimination_db=_finite(x.discrimination_db),
                overlap_pct=_r(x.overlap_fraction * 100, 1),
                csat_over_asio_dbhz=_finite(x.density_dbhz),
            )

        return AdjacentSatelliteResult(
            name=a.satellite.name,
            longitude_deg=a.satellite.longitude_deg,
            pattern=a.pattern,
            orthogonal_polarization=a.satellite.orthogonal_polarization,
            nominal=a.satellite.nominal,
            uplink=leg(a.uplink),
            downlink=leg(a.downlink),
        )

    @staticmethod
    def _with_pilots(modcod: ModCod, c: CarrierParams) -> ModCod:
        """
        With DVB-S2 pilots the PLFRAME has 36 more symbols after every 16 slots: the spectral efficiency of the standard
        ModCod (ETSI table, no pilots) falls by the ratio of the frame efficiencies; the threshold stays (EN 302 307-1).
        """
        if not c.pilots or c.modem_id is not None:
            return modcod
        spec = DVBS2X_MODCODS.get((modcod.modulation, modcod.fec_rate))
        without = plframe_efficiency(spec.bits_per_symbol, pilots=False) if spec else None
        with_pilots = plframe_efficiency(spec.bits_per_symbol, pilots=True) if spec else None
        if without is None or with_pilots is None:
            return modcod
        return replace(modcod, spectral_efficiency=modcod.spectral_efficiency * with_pilots / without)

    @staticmethod
    def _with_given_threshold(modcod: ModCod, c: CarrierParams) -> ModCod:
        """
        The ModCod with the demodulator threshold of the equipment when the user gave it (Es/N0, or Eb/N0 that is
        converted with the spectral efficiency of the ModCod: Es/N0 = Eb/N0 + 10·log10 η). The ModCod itself still
        defines the spectral efficiency, hence the symbol rate and the bandwidth.
        """
        if c.required_es_n0_db is not None:
            return replace(modcod, ideal_es_n0_db=c.required_es_n0_db)
        if c.required_eb_n0_db is not None:
            return replace(modcod, ideal_es_n0_db=c.required_eb_n0_db + 10 * math.log10(modcod.spectral_efficiency))
        return modcod

    def _carrier(self, request: BudgetRequest, modcod: ModCod, auto: AutoInputs) -> CarrierSpec:
        c = request.carrier
        roll_off = auto.pick("carrier.roll_off", c.roll_off, TYPICAL_ROLL_OFF)
        overhead = auto.pick("carrier.overhead_pct", c.overhead_pct, 0.0, "%", record=False)
        options = {
            # Расстояние между несущими обычно равно полосе несущей: 1 + roll-off (так выделяют полосу и в SatMaster Pro)
            "spacing_factor": auto.pick("carrier.spacing_factor", c.spacing_factor, 1.0 + roll_off, "", "computed"),
            "allocation_step_hz": auto.pick(
                "carrier.allocation_step_mhz", c.allocation_step_mhz, TYPICAL_ALLOCATION_STEP_MHZ, "МГц"
            )
            * 1e6,
            "implementation_loss_db": auto.pick("carrier.implementation_loss_db", c.implementation_loss_db, 0.0, "дБ"),
            "system_margin_db": auto.pick("carrier.system_margin_db", c.system_margin_db, TYPICAL_SYSTEM_MARGIN_DB, "дБ"),
            "spreading_gain_db": auto.pick("carrier.spreading_gain_db", c.spreading_gain_db, 0.0, "дБ", record=False),
        }
        cnc = (
            CarrierInCarrierSpec(
                other_downlink_eirp_dbw=c.cnc_other_downlink_eirp_dbw,
                other_symbol_rate_sps=None if c.cnc_other_symbol_rate_msps is None else c.cnc_other_symbol_rate_msps * 1e6,
                loop_delay_ms=c.cnc_loop_delay_ms,
            )
            if c.carrier_in_carrier
            else None
        )
        if c.symbol_rate_msps is not None:
            return CarrierSpec.from_symbol_rate(
                modcod, c.symbol_rate_msps * 1e6, overhead, roll_off=roll_off, carrier_in_carrier=cnc, **options
            )
        if c.occupied_bandwidth_mhz is not None:
            return CarrierSpec.from_occupied_bandwidth(
                modcod, c.occupied_bandwidth_mhz * 1e6, roll_off, overhead, carrier_in_carrier=cnc, **options
            )
        # Скорость не задана только когда её ищут (solve_for): берётся любое значение для сборки модели
        rate_mbps = c.information_rate_mbps if c.information_rate_mbps is not None else 1.0
        return CarrierSpec(modcod, rate_mbps * 1e6, overhead, roll_off, carrier_in_carrier=cnc, **options)

    def _build(
        self, request: BudgetRequest
    ) -> tuple[CarrierBudget, tuple[Assumption, ...], tuple[AdjacentSatelliteAssessment, ...]]:
        auto = AutoInputs()
        up, down, tp, c = request.uplink, request.downlink, request.satellite.transponder, request.carrier
        propagation = self._propagation_factory(int(request.rainfall_map[-1]))
        catalog = self._catalog(c.modem_id, c.standard)
        modcod = self._with_given_threshold(self._with_pilots(catalog.get(c.modulation, c.fec_rate), c), c)
        carrier = self._carrier(request, modcod, auto)
        if isinstance(catalog, Modem):
            catalog.check_symbol_rate(carrier.symbol_rate_sps, modcod.modulation)

        band_up, band_down = self._bands(request, auto)
        uplink_site = self._site(up.site, "uplink", auto, propagation, band_up, request.satellite.longitude_deg)
        downlink_site = self._site(down.site, "downlink", auto, propagation, band_down, request.satellite.longitude_deg)
        adjacent = self._adjacent_satellites(request, uplink_site, downlink_site, auto)
        nominal = (
            self._nominal_neighbours(request, uplink_site, downlink_site, auto)
            if request.typical_neighbours
            and not adjacent
            and (self._needs_typical_neighbours(up.interference) or self._needs_typical_neighbours(down.interference))
            else ()
        )
        lnb_noise_figure_db, lnb_temperature_k = self._lnb(down, auto, band_down)
        rate_is_unknown = c.information_rate_mbps is None and c.symbol_rate_msps is None and c.occupied_bandwidth_mhz is None
        point = self._transponder_backoff(tp, auto, carrier, rate_is_unknown, band_down)
        hpa_c_over_imo = auto.pick("uplink.hpa_c_over_imo_dbhz", up.hpa_c_over_imo_dbhz, TYPICAL_HPA_C_OVER_IMO_DBHZ, "дБ·Гц")
        carriers_per_hpa = int(auto.pick("uplink.carriers_per_hpa", up.carriers_per_hpa, 1, record=False))
        hpa_output_backoff = (
            up.hpa_output_backoff_db
            if up.hpa_output_backoff_db is not None
            else auto.pick(
                "uplink.hpa_output_backoff_db",
                None,
                typical_hpa_output_backoff_db(carriers_per_hpa, modcod.modulation, modcod.fec_rate),
                "дБ",
            )
        )
        if point.c_over_im_db is None and not point.c_over_im_follows:
            auto.note("transponder.c_over_im_db", None, "дБ", "not_accounted")
        budget = CarrierBudget(
            uplink=UplinkSpec(
                site=uplink_site,
                interference=self._densities(
                    up.interference, "uplink", auto, [a.uplink.density_dbhz for a in adjacent], up.site.frequency_ghz, request.frequency_reuse is not None, band_up,
                    [a.uplink.density_dbhz for a in nominal] if request.typical_neighbours else None,
                ),
                hpa_c_over_imo_dbhz=hpa_c_over_imo,
                hpa_output_backoff_db=hpa_output_backoff,
                hpa_backoff_is_typical=up.hpa_output_backoff_db is None,
                power_control_db=auto.pick("uplink.power_control_db", up.power_control_db, 0.0, "дБ", record=False),
                carriers_per_hpa=carriers_per_hpa,
                hpa_type=auto.pick_text("uplink.hpa_type", up.hpa_type, TYPICAL_HPA_TYPE),
            ),
            downlink=DownlinkSpec(
                site=downlink_site,
                interference=self._densities(
                    down.interference, "downlink", auto, [a.downlink.density_dbhz for a in adjacent], down.site.frequency_ghz, request.frequency_reuse is not None, band_down,
                    [a.downlink.density_dbhz for a in nominal] if request.typical_neighbours else None,
                ),
                antenna_noise_temperature_k=down.antenna_noise_temperature_k,
                lnb_noise_figure_db=lnb_noise_figure_db,
                lnb_temperature_k=lnb_temperature_k,
                reference_temperature_k=down.reference_temperature_k,
                mean_radiating_temperature_k=down.mean_radiating_temperature_k,
            ),
            satellite_longitude_deg=request.satellite.longitude_deg,
            transponder=TransponderSpec(
                sfd_reference_dbw_m2=tp.sfd_reference_dbw_m2,
                g_over_t_reference_db_k=auto.pick(
                    "transponder.g_over_t_reference_db_k", tp.g_over_t_reference_db_k, 0.0, "дБ/К", record=False
                ),
                g_over_t_uplink_db_k=tp.g_over_t_uplink_db_k,
                eirp_saturation_dbw=tp.eirp_saturation_dbw,
                bandwidth=Frequency.from_mhz(tp.bandwidth_mhz),
                obo_total_db=point.obo_db,
                c_over_im_db=point.c_over_im_db,
                ibo_total_db=point.ibo_db,
                balanced_bandwidth_share=point.balanced_share,
                c_over_im_follows_back_off=point.c_over_im_follows,
                c_over_im_falls_with_fade=bool(tp.c_over_im_falls_with_fade),
                backoff_is_typical=point.is_typical,
                balanced_floor_at_modcod=point.floor_at_modcod,
                balanced_floor_obo_db=point.floor_obo_db,
                c_over_im_band=band_down,
                balanced_obo_ceiling_db=point.obo_ceiling_db,
                carrier_count=point.carrier_count,
                attenuator_pad_db=auto.pick("transponder.attenuator_pad_db", tp.attenuator_pad_db, 0.0, "дБ", record=False),
                kind=auto.pick_text("transponder.type", tp.type, TYPICAL_TRANSPONDER_TYPE),
            ),
            carrier=carrier,
            availability=AvailabilityTarget(self._overall_availability(request), request.availability.uplink_pct),
            propagation=propagation,
            frequency_reuse=self._frequency_reuse(request, auto),
        )
        return budget, tuple(auto.items), adjacent + nominal

    # --- domain → DTO -------------------------------------------------------------------

    @staticmethod
    def _uplink_case(u: UplinkCase) -> UplinkCaseResult:
        return UplinkCaseResult(
            eirp_dbw=_r(u.eirp_dbw),
            power_control_used_db=_r(u.power_control_used_db),
            ibo_total_db=_r(u.ibo_total_db),
            ibo_per_carrier_db=_r(u.ibo_per_carrier_db),
            mispoint_db=_r(u.mispoint_db),
            fspl_db=_r(u.fspl_db),
            attenuation=_attenuation(u.attenuation),
            other_losses_db=_r(u.other_losses_db),
            c_over_no_dbhz=_r(u.c_over_no_dbhz),
            c_over_n_db=_r(u.c_over_n_db),
            interference=_interference(u.interference),
            c_over_ni_db=_r(u.c_over_ni_db),
            eb_over_nio_db=_r(u.eb_over_nio_db),
        )

    @staticmethod
    def _downlink_case(d: DownlinkCase) -> DownlinkCaseResult:
        return DownlinkCaseResult(
            eirp_saturation_dbw=_r(d.eirp_saturation_dbw),
            obo_total_db=_r(d.obo_total_db),
            obo_per_carrier_db=_r(d.obo_per_carrier_db),
            eirp_per_carrier_dbw=_r(d.eirp_per_carrier_dbw),
            mispoint_db=_r(d.mispoint_db),
            fspl_db=_r(d.fspl_db),
            attenuation=_attenuation(d.attenuation),
            other_losses_db=_r(d.other_losses_db),
            noise_increase_db=_r(d.noise_increase_db),
            degradation_db=_r(d.degradation_db),
            system_noise_k=_r(d.system_noise_k),
            g_over_t_db_k=_r(d.g_over_t_db_k),
            c_over_no_dbhz=_r(d.c_over_no_dbhz),
            c_over_n_db=_r(d.c_over_n_db),
            interference=_interference(d.interference),
            c_over_ni_db=_r(d.c_over_ni_db),
            eb_over_nio_db=_r(d.eb_over_nio_db),
        )

    @staticmethod
    def _end_to_end(e: EndToEndCase) -> EndToEndResult:
        return EndToEndResult(
            c_over_no_dbhz=_r(e.c_over_no_dbhz),
            c_over_n_db=_r(e.c_over_n_db),
            interference=_interference(e.interference),
            c_over_i_db=_finite(e.c_over_i_db),
            c_over_n0io_dbhz=_r(e.c_over_n0io_dbhz),
            c_over_ni_db=_r(e.c_over_ni_db),
            eb_over_nio_db=_r(e.eb_over_nio_db),
            implementation_loss_db=_r(e.implementation_loss_db),
            system_margin_db=_r(e.system_margin_db),
            net_es_over_nio_db=_r(e.net_es_over_nio_db),
            required_es_over_nio_db=_r(e.required_es_over_nio_db),
            excess_margin_db=_r(e.excess_margin_db),
            cnc_level_ratio_db=None if e.cnc_level_ratio_db is None else _r(e.cnc_level_ratio_db),
            cnc_degradation_db=None if e.cnc_degradation_db is None else _r(e.cnc_degradation_db),
        )

    @staticmethod
    def _general(g: LegGeneral) -> LegGeneralDto:
        return LegGeneralDto(
            elevation_deg=_r(g.elevation_deg),
            azimuth_deg=_r(g.azimuth_deg),
            distance_km=_r(g.distance_km),
            delay_s=_r(g.delay_s, 6),
            antenna_efficiency_pct=_r(g.antenna_efficiency_pct),
            antenna_gain_dbi=_r(g.antenna_gain_dbi),
            availability_pct=_r(g.availability_pct, 4),
            downtime_hours=_r(g.downtime_hours, 3),
            worst_month_availability_pct=_r(g.worst_month_availability_pct, 4),
            worst_month_downtime_hours=_r(g.worst_month_downtime_hours, 3),
            xpd_rain_db=_r(g.xpd_rain_db) if math.isfinite(g.xpd_rain_db) else None,
        )

    @staticmethod
    def _station_power(p: StationPower) -> StationPowerDto:
        return StationPowerDto(
            eirp_per_carrier_dbw=_r(p.eirp_per_carrier_dbw),
            power_control_db=_r(p.power_control_db),
            total_eirp_dbw=_r(p.total_eirp_dbw),
            antenna_gain_dbi=_r(p.antenna_gain_dbi),
            flange_power_dbw=_r(p.flange_power_dbw),
            hpa_output_backoff_db=_r(p.hpa_output_backoff_db),
            waveguide_loss_db=_r(p.waveguide_loss_db),
            carriers_per_hpa=p.carriers_per_hpa,
            hpa_power_dbw=_r(p.hpa_power_dbw, 4),
            hpa_power_w=_r(p.hpa_power_w, 4),
        )

    @staticmethod
    def _space_segment(s: SpaceSegment) -> SpaceSegmentDto:
        return SpaceSegmentDto(
            overall_availability_pct=_r(s.overall_availability_pct, 4),
            information_rate_mbps=_r(s.information_rate_bps / 1e6, 4),
            information_rate_with_overhead_mbps=_r(s.information_rate_with_overhead_bps / 1e6, 4),
            transmit_rate_mbps=_r(s.transmit_rate_bps / 1e6, 4),
            symbol_rate_msps=_r(s.symbol_rate_sps / 1e6, 4),
            noise_bandwidth_dbhz=_r(s.noise_bandwidth_dbhz),
            occupied_bandwidth_mhz=_r(s.occupied_bandwidth_hz / 1e6, 4),
            minimum_allocated_bandwidth_mhz=_r(s.minimum_allocated_bandwidth_hz / 1e6, 4),
            allocated_bandwidth_mhz=_r(s.allocated_bandwidth_hz / 1e6, 4),
            link_efficiency_bps_hz=_r(s.link_efficiency_bps_hz, 3),
            bandwidth_used_pct=_r(s.bandwidth_used_pct),
            used_power_dbw=_r(s.used_power_dbw),
            power_used_pct=_r(s.power_used_pct),
            max_carriers=_r(s.max_carriers),
            limited_by=s.limited_by,
            power_equivalent_bandwidth_mhz=_r(s.power_equivalent_bandwidth_hz / 1e6, 4),
            fits_transponder=s.fits_transponder,
        )

    def _to_response(self, mode: Mode, budget: CarrierBudget, result: BudgetResult) -> BudgetResponse:
        carrier = budget.carrier
        sat = result.saturation
        return BudgetResponse(
            mode=mode,
            derived=DerivedInputsDto(
                effective_sfd_dbw_m2=_r(budget.transponder.effective_sfd_dbw_m2),
                transponder_ibo_db=_r(result.transponder_backoff.ibo_db),
                transponder_obo_db=_r(result.transponder_backoff.obo_db),
                transponder_backoff_source=result.transponder_backoff.source,
                hpa_ibo_db=_r(result.hpa_backoff.ibo_db),
                hpa_obo_db=_r(result.hpa_backoff.obo_db),
                hpa_backoff_source=result.hpa_backoff.source,
                antenna_noise_k=_r(result.antenna_noise_k),
                spectral_efficiency=_r(carrier.modcod.spectral_efficiency, 6),
                fec_rate_effective=_r(carrier.fec_rate_effective, 4),
                required_es_n0_db=_r(result.case("Clear").end_to_end.required_es_over_nio_db),
                required_eb_n0_db=_r(
                    result.case("Clear").end_to_end.required_es_over_nio_db - 10 * math.log10(carrier.modcod.spectral_efficiency)
                ),
                uplink_availability_pct=_r(100 - result.uplink_unavailability_pct, 4),
                downlink_availability_pct=_r(100 - result.downlink_unavailability_pct, 4),
            ),
            saturation=SaturationDto(
                gain_1m2_db=_r(sat.gain_1m2_db),
                uplink_c_over_no_dbhz=_r(sat.uplink_c_over_no_dbhz),
                downlink_c_over_no_dbhz=_r(sat.downlink_c_over_no_dbhz),
                total_c_over_no_dbhz=_r(sat.total_c_over_no_dbhz),
                uplink_eirp_for_saturation_dbw=_r(sat.uplink_eirp_for_saturation_dbw),
            ),
            uplink_general=self._general(result.uplink_general),
            downlink_general=self._general(result.downlink_general),
            cases=[
                CaseResultDto(
                    name=case.name,
                    uplink=self._uplink_case(case.uplink),
                    downlink=self._downlink_case(case.downlink),
                    end_to_end=self._end_to_end(case.end_to_end),
                    eirp_density=EirpDensityResult(
                        flange_transmit_dbw_hz=_r(case.eirp_density.flange_transmit_dbw_hz),
                        satellite_dbw_hz=_r(case.eirp_density.satellite_dbw_hz),
                        flange_receive_dbw_hz=_r(case.eirp_density.flange_receive_dbw_hz),
                    ),
                )
                for case in result.cases
            ],
            station_power=self._station_power(result.station_power),
            space_segment=self._space_segment(result.space_segment),
            link_works=result.worst_excess_margin_db >= -0.005 and result.fits_transponder and result.cnc_supported,
        )
