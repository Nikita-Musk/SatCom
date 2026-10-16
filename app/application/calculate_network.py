"""
The network calculation: carriers that share a transponder, sized in balance of bandwidth and power.

Every direction is a verified single-carrier budget (`CalculateCarrierBudget`); this layer decides what the carriers share:
  * ModCod AUTO — per carrier the ModCod that uses the transponder in balance: it minimises the larger of the bandwidth share and
    the power share (PEB) of the carrier, which is where the two curves cross (a higher ModCod needs less band and more power);
  * the operating point of the transponder — the back-off at which the carriers, each with the least power that closes it, take
    exactly all the output power of the transponder (the deepest back-off the program plans is OBO 6 dB, the highest drive OBO 1 dB);
    the C/IM and the IBO follow from the amplifier law and the number of carriers; a back-off typed by the user is kept;
  * task `fill_transponder` — the rates are scaled (in the ratio of the weights) until the limiting resource is used up.
"""
import math
from dataclasses import dataclass, field

from app.application.auto_inputs import TYPICAL_ROLL_OFF
from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.application.network_links import link_request, shared_transponder
from app.calculations.multi_carrier import PLANNED_OBO_CEILING_DB, SHARED_TRANSPONDER_OBO_DB
from app.domain.waveform import ModCod
from app.schemas.budget import BudgetRequest, BudgetResponse, ValidityNoteDto
from app.schemas.network import (
    NetworkRequest,
    NetworkResponse,
    NetworkRow,
    TransponderTotals,
)

OBO_FLOOR_DB = 1.0  # the highest drive of a shared transponder (the amplifier law is measured from OBO 1 dB)
POWER_TOLERANCE = 0.01  # the carriers take the output power within 1 %
BALANCE_TOLERANCE = 0.10  # bandwidth and power shares within 10 % of each other: balanced
FULL = 1.0 + 1e-4
SPARE_POWER_BELOW = 0.97  # at the deepest back-off the carriers take less than this share of the power: power is spare
MAX_SOLVER_STEPS = 7


@dataclass
class _Point:
    """The transponder with the carriers sized: one response per direction."""

    obo_db: float
    responses: list[BudgetResponse]
    kind: str  # balanced / spare_power / power_limited / given
    modcods: list[ModCod]


@dataclass
class _State:
    notes: list[str] = field(default_factory=list)
    cache: dict[str, BudgetResponse | None] = field(default_factory=dict)
    last_error: str = ""


class CalculateNetwork:
    def __init__(self, use_case: CalculateCarrierBudget) -> None:
        self._use_case = use_case

    # --- public --------------------------------------------------------------------------

    def execute(self, request: NetworkRequest) -> NetworkResponse:
        state = _State()
        if request.task == "fill_transponder":
            point, rates = self._fill(request, state)
        else:
            rates = [link.carrier.information_rate_mbps or 0.0 for link in request.links]
            point = self._plan(request, rates, state)
        return self._response(request, point, state)

    # --- evaluation ----------------------------------------------------------------------

    def _evaluate(self, budget: BudgetRequest, state: _State) -> BudgetResponse | None:
        key = budget.model_dump_json()
        if key not in state.cache:
            try:
                state.cache[key] = self._use_case.execute(budget)
            except ValueError as exc:
                state.last_error = str(exc)
                state.cache[key] = None
        return state.cache[key]

    def _requests(self, network: NetworkRequest, modcods: list[ModCod], rates: list[float], obo_db: float | None) -> list[BudgetRequest]:
        n = len(network.links)
        out = []
        for link, modcod, rate in zip(network.links, modcods, rates, strict=True):
            transponder = shared_transponder(network, n, obo_db) if n > 1 else network.satellite.transponder.model_copy(deep=True)
            if n == 1:
                transponder.carriers = 1
            out.append(link_request(network, link, (modcod.modulation, modcod.fec_rate), transponder, rate))
        return out

    # --- ModCod: the balanced one --------------------------------------------------------

    def _candidates(self, network: NetworkRequest, index: int) -> list[ModCod]:
        carrier = network.links[index].carrier
        found = self._use_case.modcods_for(carrier.modem_id, carrier.standard)
        return sorted(found, key=lambda m: m.spectral_efficiency)

    def _select(self, network: NetworkRequest, index: int, rate: float, obo_db: float | None, state: _State) -> ModCod:
        """The ModCod where the bandwidth share and the power share of the carrier cross: the carrier uses both in balance."""
        link = network.links[index]
        if link.carrier.modulation is not None:
            return next(
                m
                for m in self._candidates(network, index)
                if (m.modulation, m.fec_rate) == (link.carrier.modulation, link.carrier.fec_rate)
            )
        candidates = self._candidates(network, index)
        n = len(network.links)
        measured: dict[int, tuple[float, float] | None] = {}

        def measure(i: int) -> tuple[float, float] | None:
            """(bandwidth %, power %) of the carrier with this ModCod; power inf when the link cannot be closed; None when impossible."""
            if i not in measured:
                modcod = candidates[i]
                transponder = shared_transponder(network, n, obo_db) if n > 1 else network.satellite.transponder.model_copy(deep=True)
                if n == 1:
                    transponder.carriers = 1
                request = link_request(network, link, (modcod.modulation, modcod.fec_rate), transponder, rate)
                response = self._evaluate(request, state)
                if response is None:
                    measured[i] = (0.0, math.inf) if "cannot be reached" in state.last_error else None
                else:
                    sp = response.space_segment
                    measured[i] = (sp.bandwidth_used_pct, sp.power_used_pct)
            return measured[i]

        def power_bound(i: int) -> bool:
            m = measure(i)
            return m is None or m[1] >= m[0]

        lo, hi = 0, len(candidates) - 1
        if not power_bound(hi):
            crossing = hi + 1  # bandwidth-bound even at the highest ModCod
        else:
            while lo < hi:
                mid = (lo + hi) // 2
                if power_bound(mid):
                    hi = mid
                else:
                    lo = mid + 1
            crossing = lo
        best: tuple[float, int] | None = None
        for i in (crossing - 1, crossing):
            if 0 <= i < len(candidates):
                m = measure(i)
                if m is not None and math.isfinite(m[1]) and m[0] <= 100.0 and m[1] <= 100.0:
                    cost = max(m)
                    if best is None or cost < best[0] - 1e-9 or (abs(cost - best[0]) <= 1e-9 and i > best[1]):
                        best = (cost, i)
        if best is None:  # the crossing has no workable neighbour: the best workable ModCod anywhere
            for i in range(len(candidates) - 1, -1, -1):
                m = measure(i)
                if m is not None and math.isfinite(m[1]) and m[0] <= 100.0 and m[1] <= 100.0:
                    best = (max(m), i)
                    break
        if best is None:
            raise ValueError(
                f"No ModCod closes the direction {link.source} → {link.destination} within the transponder at this rate and availability"
            )
        chosen = candidates[best[1]]
        state.notes.append(
            f"{link.source} → {link.destination}: ModCod {chosen.modulation} {chosen.fec_rate} (AUTO: the one that balances bandwidth and power)"
        )
        return chosen

    # --- the operating point -------------------------------------------------------------

    def _sized(
        self, network: NetworkRequest, modcods: list[ModCod], rates: list[float], obo_db: float | None, state: _State
    ) -> tuple[list[BudgetResponse], float] | None:
        """All carriers sized at this back-off and the share of the output power they take; None when one cannot be calculated."""
        responses = []
        for request in self._requests(network, modcods, rates, obo_db):
            response = self._evaluate(request, state)
            if response is None:
                return None
            responses.append(response)
        return responses, sum(r.space_segment.power_used_pct for r in responses) / 100.0

    def _operating_point(self, network: NetworkRequest, modcods: list[ModCod], rates: list[float], state: _State) -> _Point:
        n = len(network.links)
        transponder = network.satellite.transponder
        typed = transponder.obo_total_db is not None or transponder.ibo_total_db is not None
        if n == 1 or typed:
            sized = self._sized(network, modcods, rates, None, state)
            if sized is None:
                raise ValueError(state.last_error)
            responses, _ = sized
            kind = "given" if typed else responses[0].derived.transponder_backoff_source
            return _Point(responses[0].derived.transponder_obo_db, responses, "given" if typed else _kind(kind), modcods)

        deepest = self._sized(network, modcods, rates, PLANNED_OBO_CEILING_DB, state)
        if deepest is not None and deepest[1] <= 1.0 + POWER_TOLERANCE:
            kind = "balanced" if deepest[1] >= SPARE_POWER_BELOW else "spare_power"
            return _Point(PLANNED_OBO_CEILING_DB, deepest[0], kind, modcods)
        highest_drive = self._sized(network, modcods, rates, OBO_FLOOR_DB, state)
        if highest_drive is None:
            raise ValueError(state.last_error)
        if highest_drive[1] > 1.0 + POWER_TOLERANCE:
            return _Point(OBO_FLOOR_DB, highest_drive[0], "power_limited", modcods)
        # S(OBO) grows with the back-off (less output power, the same absolute need): the root of S = 1 by the secant method in ln S
        lo, hi = OBO_FLOOR_DB, PLANNED_OBO_CEILING_DB
        f_lo = math.log(max(highest_drive[1], 1e-9))
        f_hi = math.log(deepest[1]) if deepest is not None and deepest[1] > 0 else f_lo + 1.0
        best = highest_drive
        best_obo = lo
        for _ in range(MAX_SOLVER_STEPS):
            mid = lo + (hi - lo) * (-f_lo) / (f_hi - f_lo) if f_hi > f_lo else 0.5 * (lo + hi)
            mid = min(max(mid, lo + 0.02), hi - 0.02)
            trial = self._sized(network, modcods, rates, mid, state)
            if trial is None:
                hi, f_hi = mid, math.log(2.0)
                continue
            f_mid = math.log(max(trial[1], 1e-9))
            if f_mid <= 0.0:
                lo, f_lo, best, best_obo = mid, f_mid, trial, mid
                if -f_mid <= POWER_TOLERANCE:
                    break
            else:
                hi, f_hi = mid, f_mid
            if hi - lo <= 0.02:
                break
        return _Point(best_obo, best[0], "balanced", modcods)

    # --- the plan ------------------------------------------------------------------------

    def _plan(
        self,
        network: NetworkRequest,
        rates: list[float],
        state: _State,
        modcods: list[ModCod] | None = None,
    ) -> _Point:
        n = len(network.links)
        transponder = network.satellite.transponder
        typed = transponder.obo_total_db is not None or transponder.ibo_total_db is not None
        reference = transponder.obo_total_db if transponder.obo_total_db is not None else SHARED_TRANSPONDER_OBO_DB
        if n == 1:
            reference = None  # type: ignore[assignment]
        chosen = modcods
        point: _Point | None = None
        for attempt in range(3):
            if modcods is None:
                chosen = [self._select(network, i, rates[i], reference, state) for i in range(n)]
            assert chosen is not None
            point = self._operating_point(network, chosen, rates, state)
            if modcods is not None or n == 1 or typed or abs(point.obo_db - (reference or 0.0)) <= 0.3:
                break
            # the ModCods were chosen at another back-off: choose again at the one that was found (once or twice)
            reference = point.obo_db
            state.notes.append(f"ModCods chosen again at the operating point found (OBO {point.obo_db:.1f} dB)")
        assert point is not None
        return point

    # --- task: fill the transponder ------------------------------------------------------

    def _fill(self, network: NetworkRequest, state: _State) -> tuple[_Point, list[float]]:
        """
        The rates (in the ratio of the weights) at which one of the two resources is used up. With the ModCods fixed both the band and
        the power the carriers need grow in proportion to the rate, so the first scale comes from one evaluation; then it is corrected.
        The power limit is the highest drive (OBO 1 dB) unless the back-off is typed.
        """
        weights = [link.weight for link in network.links]
        total_weight = sum(weights)
        transponder_mhz = network.satellite.transponder.bandwidth_mhz
        base = [0.3 * transponder_mhz * w / total_weight for w in weights]  # a first guess, only the ModCods matter
        first = self._plan(network, base, state)
        modcods = first.modcods
        typed = network.satellite.transponder.obo_total_db is not None or network.satellite.transponder.ibo_total_db is not None

        def bandwidth_fraction(point: _Point) -> float:
            return sum(r.space_segment.allocated_bandwidth_mhz for r in point.responses) / transponder_mhz

        def power_fraction(rates: list[float]) -> float:
            """Share of the output power the carriers take at the highest drive (or at the typed back-off)."""
            n = len(network.links)
            floor = None if (typed or n == 1) else OBO_FLOOR_DB
            sized = self._sized(network, modcods, rates, floor, state)
            return sized[1] if sized is not None else math.inf

        scale = 0.99 * min(1.0 / bandwidth_fraction(first), 1.0 / max(power_fraction(base), 1e-9))
        rates = [r * scale for r in base]
        point = first
        for _ in range(4):
            point = self._plan(network, rates, state, modcods=modcods)
            bw = bandwidth_fraction(point)
            power = sum(r.space_segment.power_used_pct for r in point.responses) / 100.0
            if point.kind == "power_limited":
                factor = 0.99 / power
            elif bw > 1.0:
                factor = 0.995 / bw
            elif bw >= 0.985 or point.obo_db <= OBO_FLOOR_DB + 0.05 or len(network.links) == 1 and power >= 0.985:
                break
            else:
                factor = min(0.995 / bw, 0.995 / max(power_fraction(rates), 1e-9))
                if factor <= 1.003:
                    break
            rates = [r * factor for r in rates]
        state.notes.append(
            "Rates found (task: fill the transponder): "
            + ", ".join(f"{link.source} → {link.destination} {rate:.3f} Mbit/s" for link, rate in zip(network.links, rates, strict=True))
        )
        return point, rates

    # --- the report ----------------------------------------------------------------------

    def _response(self, network: NetworkRequest, point: _Point, state: _State) -> NetworkResponse:
        transponder = network.satellite.transponder
        rows: list[NetworkRow] = []
        validity: list[ValidityNoteDto] = []
        for link, response, modcod in zip(network.links, point.responses, point.modcods, strict=True):
            source = next(s for s in network.stations if s.name == link.source)
            destination = next(s for s in network.stations if s.name == link.destination)
            sp = response.space_segment
            direction = f"{link.source} → {link.destination}"
            rows.append(
                NetworkRow(
                    direction=direction,
                    source=link.source,
                    destination=link.destination,
                    antennas_m=f"{source.antenna_diameter_m:g} → {destination.antenna_diameter_m:g}",
                    overall_availability_pct=sp.overall_availability_pct,
                    hpa_power_w=response.station_power.hpa_power_w,
                    effective_sfd_dbw_m2=response.derived.effective_sfd_dbw_m2,
                    allocated_bandwidth_mhz=sp.allocated_bandwidth_mhz,
                    peb_mhz=sp.power_equivalent_bandwidth_mhz,
                    information_rate_mbps=sp.information_rate_mbps,
                    modcod=f"{modcod.modulation} {modcod.fec_rate}",
                    roll_off=link.carrier.roll_off if link.carrier.roll_off is not None else TYPICAL_ROLL_OFF,
                    link_efficiency_bps_hz=sp.link_efficiency_bps_hz,
                    margin_db=min(c.end_to_end.excess_margin_db for c in response.cases),
                    link_works=response.link_works,
                )
            )
            validity.extend(
                ValidityNoteDto(code=f"{direction}:{note.code}", severity=note.severity, message=f"{direction}: {note.message}")
                for note in response.validity
            )
        used_bw = sum(r.space_segment.allocated_bandwidth_mhz for r in point.responses)
        used_peb = sum(r.space_segment.power_equivalent_bandwidth_mhz for r in point.responses)
        bw_pct = used_bw / transponder.bandwidth_mhz * 100.0
        peb_pct = sum(r.space_segment.power_used_pct for r in point.responses)
        larger = max(bw_pct, peb_pct)
        limited_by = "Balanced" if larger <= 0 or abs(bw_pct - peb_pct) <= BALANCE_TOLERANCE * larger else ("Bandwidth" if bw_pct > peb_pct else "Power")
        first = point.responses[0]
        c_over_im = first.cases[0].downlink.interference.intermodulation_db
        totals = TransponderTotals(
            carriers=len(point.responses),
            bandwidth_mhz=transponder.bandwidth_mhz,
            used_bandwidth_mhz=used_bw,
            used_bandwidth_pct=bw_pct,
            used_peb_mhz=used_peb,
            used_peb_pct=peb_pct,
            limited_by=limited_by,
            ibo_db=first.derived.transponder_ibo_db,
            obo_db=first.derived.transponder_obo_db,
            c_over_im_db=c_over_im,
            operating_point=point.kind,
        )
        notes = list(dict.fromkeys(state.notes))
        notes.append(_operating_point_note(totals))
        works = all(row.link_works for row in rows) and bw_pct <= 100.0 * FULL and peb_pct <= 100.0 * FULL
        return NetworkResponse(
            topology=network.topology,
            task=network.task,
            rows=rows,
            transponder=totals,
            links=point.responses,
            notes=notes,
            validity=validity,
            network_works=works,
        )


def _kind(source: str) -> str:
    return source if source in ("balanced", "spare_power", "power_limited") else "balanced"


def _operating_point_note(totals: TransponderTotals) -> str:
    text = {
        "balanced": "the carriers take all the output power of the transponder",
        "spare_power": "the carriers need less power than the transponder has at this back-off; the load is light",
        "power_limited": "the carriers need more power than the transponder has at the highest drive",
        "given": "back-off typed by the user",
    }[totals.operating_point]
    return f"Transponder operating point: OBO {totals.obo_db:.2f} dB, IBO {totals.ibo_db:.2f} dB: {text}."
