"""
The network calculation: carriers that share a transponder, sized in balance of bandwidth and power.

Every direction is a verified single-carrier budget (`CalculateCarrierBudget`); this layer decides what the carriers share.
The network may use a FREE BAND of the transponder (the whole transponder when it is not given) and is entitled to the same share of
the output power: its PEB budget, in MHz, equals the free band. The carriers have to fit both, together:
  * ModCod AUTO — the combination of ModCods (one per direction) that uses the LEAST of the limiting resource: it minimises the larger
    of the band and the power the carriers take together, then their sum. A carrier alone may take more band and less power than its
    neighbour: only the network is balanced. A "balanced" solution that uses more of both is worse than an unbalanced one that uses less;
    balance wins only when it is also the smaller;
  * the operating point of the transponder — the output back-off (OBO 1…6 dB; IBO and C/IM follow from the amplifier law) at which the
    carriers, each with the least power that closes it, take exactly the PEB budget; a back-off typed by the user is kept;
  * task `fill_transponder` — only the free band is given: the rates (in the ratio of the weights) are scaled until the band or the
    power is used up.
The tables of the ModCods are calculated with the availability split found once per direction (the sizing is then 40 times faster);
the result is recalculated exactly (the split found by the program) at the end.
"""
import itertools
import math
from dataclasses import dataclass, field

from app.application.auto_inputs import TYPICAL_ROLL_OFF
from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.application.network_links import link_request
from app.application.validity import UNREACHABLE_NOTE_CODE
from app.calculations.multi_carrier import PLANNED_OBO_CEILING_DB, SHARED_TRANSPONDER_OBO_DB
from app.domain.waveform import ModCod
from app.schemas.budget import BudgetRequest, BudgetResponse, TransponderParams, ValidityNoteDto
from app.schemas.network import BucSummary, NetworkRequest, NetworkResponse, NetworkRow, NetworkStationParams, StationBuc, TransponderTotals

OBO_FLOOR_DB = 1.0  # the highest drive of a shared transponder (the amplifier law is measured from OBO 1 dB)
POWER_TOLERANCE = 0.01  # the carriers take the PEB budget within 1 %
BALANCE_TOLERANCE = 0.10  # band and power of the network within 10 % of each other: balanced
SPARE_POWER_BELOW = 0.97  # at the deepest back-off the carriers take less than this share of the PEB budget: power is spare
FULL = 1.0 + 1e-4
MAX_SOLVER_STEPS = 8
EXHAUSTIVE_LIMIT = 400_000  # combinations of ModCods examined one by one
UNIT_LOAD = 0.3  # task fill: first guess of the load, share of the free band (only the ModCods and the scale follow from it)
LIMIT_TOLERANCE = 1.005  # the fast budgets are a little above the exact ones: the limit is applied with this margin
PRUNE = 5.0  # a ModCod that needs more than this many times the PEB budget for one carrier is out, and every higher one with it


def _unreachable_text(response: BudgetResponse) -> str:
    """Why no uplink power closes the direction: the best C/(N+I) of its worst rain situation against the one it needs."""
    worst = min((c for c in response.cases if c.name != "Clear"), key=lambda c: c.end_to_end.excess_margin_db).end_to_end
    needed = worst.required_es_over_nio_db + worst.implementation_loss_db + worst.system_margin_db
    return (
        f"The required C/(N+I) of {needed:.1f} dB cannot be reached with any uplink power: at most {worst.c_over_ni_db:.1f} dB is "
        "possible, interference, intermodulation or the downlink limit the link"
    )


@dataclass
class _Point:
    """The transponder with the carriers sized: one response per direction."""

    obo_db: float
    responses: list[BudgetResponse]
    kind: str  # balanced / spare_power / power_limited / given
    modcods: list[ModCod]


@dataclass
class _Table:
    """The ModCods one direction could use, with the band and the PEB each would take (inf: impossible)."""

    candidates: list[ModCod]
    bandwidth_mhz: list[float]
    peb_mhz: list[float]


@dataclass
class _Calculation:
    use_case: CalculateCarrierBudget
    network: NetworkRequest
    notes: list[str] = field(default_factory=list)
    cache: dict[str, BudgetResponse | None] = field(default_factory=dict)
    splits: dict[int, float] = field(default_factory=dict)
    last_error: str = ""
    last_unreachable: bool = False  # the last failure: the requirement is out of reach for any uplink power (a higher ModCod is, too)

    def __post_init__(self) -> None:
        transponder = self.network.satellite.transponder
        self.links = self.network.links
        self.n = len(self.links)
        self.free_mhz = self.network.free_bandwidth_mhz or transponder.bandwidth_mhz
        self.partial = self.free_mhz < transponder.bandwidth_mhz * (1.0 - 1e-9)
        # the carriers of the others share the transponder when it is not all ours: the class "three and more" of the amplifier law
        self.carriers = max(self.n, 3) if self.partial else self.n
        self.typed = transponder.obo_total_db is not None or transponder.ibo_total_db is not None
        self.shared = self.carriers > 1
        self.fixed_point = self.typed or not self.shared
        # BUC power limits steer only the choice: of a sized station, and only where the program picks the ModCod
        self.limits: list[float | None] = [
            self._source(i).max_hpa_power_w if self._sized_station(i) and self.links[i].carrier.modulation is None else None for i in range(self.n)
        ]
        self.rate_limits: list[float | None] = [self._source(i).max_hpa_power_w if self._sized_station(i) else None for i in range(self.n)]
        self.least_power: dict[int, float] = {}
        self.apply_limits = True

    # --- single budgets ------------------------------------------------------------------

    def _transponder(self, obo_db: float | None) -> TransponderParams:
        transponder = self.network.satellite.transponder.model_copy(deep=True)
        transponder.carriers = self.carriers
        if obo_db is not None and not self.typed and self.shared:
            transponder.obo_total_db = obo_db
        return transponder

    def _evaluate(self, budget: BudgetRequest, keep_unreachable: bool = False) -> BudgetResponse | None:
        """
        The budget, or None when it cannot be calculated. When no uplink power reaches the required Es/No the ModCod is out
        of the AUTO choice (None); a ModCod the user gave has no alternative: like a single budget (and SatMaster) its best
        effort with the negative margin is kept (`keep_unreachable`).
        """
        key = budget.model_dump_json()
        if key not in self.cache:
            try:
                response: BudgetResponse | None = self.use_case.execute(budget)
            except ValueError as exc:
                self.last_error, self.last_unreachable = str(exc), False
                response = None
            self.cache[key] = response
        response = self.cache[key]
        if response is not None and not keep_unreachable and any(note.code == UNREACHABLE_NOTE_CODE for note in response.validity):
            self.last_error, self.last_unreachable = _unreachable_text(response), True
            return None
        return response

    def _source(self, i: int) -> NetworkStationParams:
        return next(s for s in self.network.stations if s.name == self.links[i].source)

    def _sized_station(self, i: int) -> bool:
        return self._source(i).hpa_power_w is None

    def _budget(self, i: int, modcod: ModCod, rate: float, obo_db: float | None, split: float | None = None) -> BudgetRequest:
        return link_request(self.network, self.links[i], (modcod.modulation, modcod.fec_rate), self._transponder(obo_db), rate, split)

    def _given_modcod(self, i: int) -> bool:
        return self.links[i].carrier.modulation is not None

    def _exact(self, i: int, modcod: ModCod, rate: float, obo_db: float | None) -> BudgetResponse | None:
        """The budget with the availability split found by the program."""
        return self._evaluate(self._budget(i, modcod, rate, obo_db), keep_unreachable=self._given_modcod(i))

    def _fast(self, i: int, modcod: ModCod, rate: float, obo_db: float | None) -> BudgetResponse | None:
        """The budget with the availability split of this direction found once (sized stations): the same split suits every ModCod."""
        if not self._sized_station(i):
            return self._exact(i, modcod, rate, obo_db)
        if i not in self.splits:
            candidates = self._candidates(i)
            middle = len(candidates) // 2
            for j in sorted(range(len(candidates)), key=lambda index: abs(index - middle)):
                response = self._exact(i, candidates[j], rate, obo_db)
                if response is not None:
                    self.splits[i] = response.derived.uplink_availability_pct
                    break
            else:
                return None
        return self._evaluate(self._budget(i, modcod, rate, obo_db, self.splits[i]), keep_unreachable=self._given_modcod(i))

    # --- ModCods: the combination that uses the least ------------------------------------

    def _candidates(self, i: int) -> list[ModCod]:
        carrier = self.links[i].carrier
        found = sorted(self.use_case.modcods_for(carrier.modem_id, carrier.standard), key=lambda m: m.spectral_efficiency)
        if carrier.modulation is not None:
            found = [m for m in found if (m.modulation, m.fec_rate) == (carrier.modulation, carrier.fec_rate)]
            if not found:
                link = self.links[i]
                raise ValueError(f"The ModCod {carrier.modulation} {carrier.fec_rate} of {link.source} → {link.destination} is not in the catalog")
        return found

    def _table(self, i: int, rate: float, obo_db: float | None) -> _Table:
        candidates = self._candidates(i)
        bandwidth = [math.inf] * len(candidates)
        peb = [math.inf] * len(candidates)
        for j, modcod in enumerate(candidates):
            response = self._fast(i, modcod, rate, obo_db)
            if response is None:
                if self.last_unreachable and any(math.isfinite(v) for v in peb[:j]):
                    break  # the power needed only grows with the efficiency: no higher ModCod can close the link either
                continue
            hpa = response.station_power.hpa_power_w
            self.least_power[i] = min(hpa, self.least_power.get(i, math.inf))
            limit = self.limits[i] if self.apply_limits else None
            if limit is not None and hpa > limit * LIMIT_TOLERANCE:
                continue  # this station cannot send that much: the ModCod is out of the choice
            bandwidth[j] = response.space_segment.allocated_bandwidth_mhz
            peb[j] = response.space_segment.power_equivalent_bandwidth_mhz
            if peb[j] > PRUNE * self.free_mhz:
                break
        return _Table(candidates, bandwidth, peb)

    @staticmethod
    def _crossing(table: _Table, indices: list[int]) -> int:
        """The ModCod where the band and the PEB of one carrier cross: the smaller of the two larger ones."""
        return min(indices, key=lambda j: max(table.bandwidth_mhz[j], table.peb_mhz[j]))

    def _choose(self, rates: list[float], obo_db: float | None) -> list[ModCod]:
        """The ModCods that minimise the larger of the band and the PEB the carriers take together, then their sum."""
        tables = [self._table(i, rates[i], obo_db) for i in range(self.n)]
        feasible = [
            [j for j in range(len(t.candidates)) if math.isfinite(t.peb_mhz[j]) and math.isfinite(t.bandwidth_mhz[j])] for t in tables
        ]
        for i, indices in enumerate(feasible):
            limit = self.limits[i] if self.apply_limits else None
            if not indices and limit is not None and self.least_power.get(i, math.inf) > limit * LIMIT_TOLERANCE:
                link = self.links[i]
                raise ValueError(
                    f"The direction {link.source} → {link.destination} needs at least {self.least_power[i]:.1f} W of HPA power with any ModCod, "
                    f"the BUC limit of {link.source} is {limit:g} W: raise the limit or lower the rate"
                )
            if not indices:
                raise ValueError(
                    f"No ModCod closes the direction {self.links[i].source} → {self.links[i].destination} at this rate and availability"
                    + (f": {self.last_error}" if self.last_error else "")
                )

        def key(chosen: tuple[int, ...]) -> tuple[float, float]:
            band = sum(tables[i].bandwidth_mhz[j] for i, j in enumerate(chosen))
            power = sum(tables[i].peb_mhz[j] for i, j in enumerate(chosen))
            return (round(max(band, power) / self.free_mhz, 9), (band + power) / self.free_mhz)

        if math.prod(len(indices) for indices in feasible) <= EXHAUSTIVE_LIMIT:
            best = min(itertools.product(*feasible), key=key)
        else:  # many carriers: descend from the ModCod where the band and the power of each carrier cross
            best = tuple(self._crossing(t, indices) for t, indices in zip(tables, feasible, strict=True))
            improved = True
            while improved:
                improved = False
                for i, indices in enumerate(feasible):
                    for j in indices:
                        trial = best[:i] + (j,) + best[i + 1 :]
                        if key(trial) < key(best):
                            best, improved = trial, True
        chosen = [tables[i].candidates[j] for i, j in enumerate(best)]
        band = sum(tables[i].bandwidth_mhz[j] for i, j in enumerate(best))
        power = sum(tables[i].peb_mhz[j] for i, j in enumerate(best))
        for link, modcod in zip(self.links, chosen, strict=True):
            if link.carrier.modulation is None:
                self.notes.append(f"{link.source} → {link.destination}: ModCod {modcod.modulation} {modcod.fec_rate} ({link.carrier.standard}), AUTO")
        if any(link.carrier.modulation is None for link in self.links):
            self.notes.append(
                f"ModCods AUTO: the combination that uses the least of the limiting resource of the network (band {band:.2f} MHz, PEB {power:.2f} MHz "
                f"of {self.free_mhz:g} MHz at the reference back-off)"
            )
        return chosen

    # --- the operating point -------------------------------------------------------------

    def _sized(
        self, modcods: list[ModCod], rates: list[float], obo_db: float | None, exact: bool
    ) -> tuple[list[BudgetResponse], float] | None:
        """All carriers sized at this back-off and the share of the PEB budget they take; None when one cannot be calculated."""
        responses = []
        for i, (modcod, rate) in enumerate(zip(modcods, rates, strict=True)):
            response = self._exact(i, modcod, rate, obo_db) if exact else self._fast(i, modcod, rate, obo_db)
            if response is None:
                return None
            responses.append(response)
        return responses, sum(r.space_segment.power_equivalent_bandwidth_mhz for r in responses) / self.free_mhz

    def _operating_point(self, modcods: list[ModCod], rates: list[float]) -> _Point:
        """The back-off at which the carriers take the PEB budget (found with the fast budgets; the point is not yet exact)."""
        if self.fixed_point:
            sized = self._sized(modcods, rates, None, exact=False)
            if sized is None:
                raise ValueError(self.last_error)
            responses = sized[0]
            source = responses[0].derived.transponder_backoff_source
            return _Point(responses[0].derived.transponder_obo_db, responses, "given" if self.typed else _kind(source), modcods)

        deepest = self._sized(modcods, rates, PLANNED_OBO_CEILING_DB, exact=False)
        if deepest is not None and deepest[1] <= 1.0 + POWER_TOLERANCE:
            kind = "balanced" if deepest[1] >= SPARE_POWER_BELOW else "spare_power"
            return _Point(PLANNED_OBO_CEILING_DB, deepest[0], kind, modcods)
        highest_drive = self._sized(modcods, rates, OBO_FLOOR_DB, exact=False)
        if highest_drive is None:
            raise ValueError(self.last_error)
        if highest_drive[1] > 1.0 + POWER_TOLERANCE:
            return _Point(OBO_FLOOR_DB, highest_drive[0], "power_limited", modcods)
        # S(OBO) grows with the back-off (less output power, the same absolute need): the root of S = 1 by the secant method in ln S
        lo, hi = OBO_FLOOR_DB, PLANNED_OBO_CEILING_DB
        f_lo = math.log(max(highest_drive[1], 1e-9))
        f_hi = math.log(deepest[1]) if deepest is not None and deepest[1] > 0 else f_lo + 1.0
        best, best_obo = highest_drive, lo
        for _ in range(MAX_SOLVER_STEPS):
            mid = lo + (hi - lo) * (-f_lo) / (f_hi - f_lo) if f_hi > f_lo else 0.5 * (lo + hi)
            mid = min(max(mid, lo + 0.02), hi - 0.02)
            trial = self._sized(modcods, rates, mid, exact=False)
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

    def _exact_point(self, point: _Point, rates: list[float]) -> _Point:
        """The same point with the budgets calculated exactly (the availability split found by the program for the chosen ModCods)."""
        sized = self._sized(point.modcods, rates, None if self.fixed_point else point.obo_db, exact=True)
        if sized is None:
            raise ValueError(self.last_error)
        return _Point(sized[0][0].derived.transponder_obo_db, sized[0], point.kind, point.modcods)

    # --- the plan ------------------------------------------------------------------------

    def _reference_obo(self) -> float | None:
        if not self.shared:
            return None
        transponder = self.network.satellite.transponder
        return transponder.obo_total_db if transponder.obo_total_db is not None else SHARED_TRANSPONDER_OBO_DB

    def plan(self, rates: list[float]) -> _Point:
        """
        ModCods and operating point. The BUC limits are applied from the second pass on: the power a station needs depends on the back-off
        of the transponder, so the limit is checked at the back-off that was found, not at the reference one.
        """
        reference = self._reference_obo()
        limited = any(limit is not None for limit in self.limits) and not self.fixed_point
        self.apply_limits = not limited
        point: _Point | None = None
        for _ in range(4):
            self.least_power.clear()
            chosen = self._choose(rates, reference)
            point = self._operating_point(chosen, rates)
            moved = not self.fixed_point and abs(point.obo_db - (reference or 0.0)) > 0.3
            if self.apply_limits and not moved:
                break
            if moved:
                reference = point.obo_db  # the ModCods were chosen at another back-off: choose again at the one that was found
                self.notes.append(f"ModCods chosen again at the operating point found (OBO {point.obo_db:.1f} dB)")
            self.apply_limits = True
        assert point is not None
        return self._exact_point(point, rates)

    # --- task: only the free band is given -----------------------------------------------

    def _limit_ratio(self, responses: list[BudgetResponse]) -> float:
        """The largest share of its BUC limit a station uses (0 when no station has a limit)."""
        ratios = [r.station_power.hpa_power_w / limit for r, limit in zip(responses, self.rate_limits, strict=True) if limit is not None]
        return max(ratios, default=0.0)

    def _fraction(self, responses: list[BudgetResponse]) -> tuple[float, float]:
        band = sum(r.space_segment.allocated_bandwidth_mhz for r in responses) / self.free_mhz
        power = sum(r.space_segment.power_equivalent_bandwidth_mhz for r in responses) / self.free_mhz
        return band, power

    def fill(self) -> tuple[_Point, list[float]]:
        """
        The highest rates (in the ratio of the weights) that fit the free band and its PEB budget. With the ModCods fixed, the band and the
        power both grow in proportion to the rate: the first scale comes from one evaluation, then it is corrected. The power limit is the
        highest drive (OBO 1 dB) unless the back-off is typed.
        """
        weights = [link.weight for link in self.links]
        unit = [UNIT_LOAD * self.free_mhz * w / sum(weights) for w in weights]
        reference = self._reference_obo()
        floor = None if self.fixed_point else OBO_FLOOR_DB
        rates = unit
        point: _Point | None = None
        previous: list[tuple[str, str]] | None = None
        for _ in range(3):
            chosen = self._choose(rates, reference)
            signature = [(m.modulation, m.fec_rate) for m in chosen]
            if signature == previous:
                break
            previous = signature
            at_floor = self._sized(chosen, unit, floor, exact=False)
            point = self._operating_point(chosen, unit)
            if at_floor is None:
                raise ValueError(self.last_error)
            band, _ = self._fraction(point.responses)
            unit_limit = self._limit_ratio(at_floor[0])
            scale = 0.995 * min(1.0 / band, 1.0 / max(at_floor[1], 1e-9), 1.0 / unit_limit if unit_limit > 0 else math.inf)
            rates = [r * scale for r in unit]
            hpa = 0.0
            for _ in range(6):
                point = self._operating_point(chosen, rates)
                band, power = self._fraction(point.responses)
                hpa = self._limit_ratio(point.responses)
                if hpa > 1.0:
                    factor = 0.995 / hpa
                elif point.kind == "power_limited":
                    factor = 0.995 / power
                elif band > 1.0:
                    factor = 0.9975 / band
                elif band >= 0.995 or hpa >= 0.995 or (power >= 0.995 and (point.obo_db <= OBO_FLOOR_DB + 0.05 or self.fixed_point)):
                    break
                else:
                    sized = self._sized(chosen, rates, floor, exact=False)
                    factor = min(0.9975 / band, 0.9975 / max(sized[1] if sized else math.inf, 1e-9), 0.9975 / hpa if hpa > 0 else math.inf)
                    if factor <= 1.002:
                        break
                rates = [r * factor for r in rates]
            moved = not (self.fixed_point or reference is None or abs(point.obo_db - reference) <= 0.3)
            if not moved and hpa < 0.9:
                break
            # the ModCods were chosen at another back-off or without the BUC limit biting: choose again at the rates found
            reference = point.obo_db if moved else reference
            self.notes.append(
                f"ModCods chosen again at the operating point found (OBO {point.obo_db:.1f} dB)" if moved else "ModCods chosen again under the BUC power limit"
            )
        assert point is not None
        point = self._exact_point(point, rates)
        self.notes.append(
            "Rates found (task: fill the free band): "
            + ", ".join(f"{link.source} → {link.destination} {rate:.3f} Mbit/s" for link, rate in zip(self.links, rates, strict=True))
        )
        return point, rates

    # --- the report ----------------------------------------------------------------------

    def response(self, point: _Point) -> NetworkResponse:
        network = self.network
        transponder = network.satellite.transponder
        rows: list[NetworkRow] = []
        validity: list[ValidityNoteDto] = []
        for link, response, modcod in zip(self.links, point.responses, point.modcods, strict=True):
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
                    hpa_limit_w=source.max_hpa_power_w,
                    effective_sfd_dbw_m2=response.derived.effective_sfd_dbw_m2,
                    allocated_bandwidth_mhz=sp.allocated_bandwidth_mhz,
                    peb_mhz=sp.power_equivalent_bandwidth_mhz,
                    information_rate_mbps=sp.information_rate_mbps,
                    standard=link.carrier.standard,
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
            if source.max_hpa_power_w is not None and response.station_power.hpa_power_w > source.max_hpa_power_w * 1.0005:
                validity.append(
                    ValidityNoteDto(
                        code=f"{direction}:hpa_limit",
                        severity="warning",
                        message=(
                            f"{direction}: the HPA power {response.station_power.hpa_power_w:.1f} W exceeds the BUC limit of {link.source} "
                            f"({source.max_hpa_power_w:g} W). The limit steers only the choice; this ModCod or power was given, so it is calculated as it is"
                        ),
                    )
                )
        used_bw = sum(r.space_segment.allocated_bandwidth_mhz for r in point.responses)
        used_peb = sum(r.space_segment.power_equivalent_bandwidth_mhz for r in point.responses)
        bw_pct = used_bw / self.free_mhz * 100.0
        peb_pct = used_peb / self.free_mhz * 100.0
        larger = max(bw_pct, peb_pct)
        limited_by = "Balanced" if larger <= 0 or abs(bw_pct - peb_pct) <= BALANCE_TOLERANCE * larger else ("Bandwidth" if bw_pct > peb_pct else "Power")
        if network.task == "fill_transponder" and self._limit_ratio(point.responses) >= 0.99 and larger < 98.5:
            limited_by = "BUC"  # the rates stop at the power limit of a station while the transponder still has band and power
        first = point.responses[0]
        totals = TransponderTotals(
            carriers=len(point.responses),
            bandwidth_mhz=transponder.bandwidth_mhz,
            free_bandwidth_mhz=self.free_mhz,
            used_bandwidth_mhz=used_bw,
            used_bandwidth_pct=bw_pct,
            used_peb_mhz=used_peb,
            used_peb_pct=peb_pct,
            limited_by=limited_by,
            ibo_db=first.derived.transponder_ibo_db,
            obo_db=first.derived.transponder_obo_db,
            c_over_im_db=first.cases[0].downlink.interference.intermodulation_db,
            operating_point=point.kind,
        )
        stations: list[StationBuc] = []
        for station in network.stations:
            sent = [row for row in rows if row.source == station.name]
            if not sent:
                continue
            power = max(row.hpa_power_w for row in sent)
            stations.append(
                StationBuc(
                    station=station.name,
                    antenna_diameter_m=station.antenna_diameter_m,
                    carriers=len(sent),
                    power_w=power,
                    limit_w=station.max_hpa_power_w,
                    share_of_limit_pct=power / station.max_hpa_power_w * 100.0 if station.max_hpa_power_w is not None else None,
                )
            )
        largest = max(stations, key=lambda b: b.power_w)
        buc = BucSummary(stations=stations, max_power_w=largest.power_w, max_station=largest.station)
        notes = list(dict.fromkeys(self.notes))
        notes.append(f"BUC: the largest in the network is {largest.power_w:.1f} W ({largest.station}).")
        if self.partial:
            notes.append(
                f"Free band {self.free_mhz:g} MHz of the transponder {transponder.bandwidth_mhz:g} MHz: the network may use {self.free_mhz:g} MHz of band and "
                f"{self.free_mhz:g} MHz of PEB; the carriers of the others share the transponder (amplifier law of three and more carriers)."
            )
        notes.append(_operating_point_note(totals))
        works = all(row.link_works for row in rows) and bw_pct <= 100.0 * FULL and peb_pct <= 100.0 * FULL
        return NetworkResponse(
            topology=network.topology,
            task=network.task,
            rows=rows,
            transponder=totals,
            buc=buc,
            links=point.responses,
            notes=notes,
            validity=validity,
            network_works=works,
        )


class CalculateNetwork:
    def __init__(self, use_case: CalculateCarrierBudget) -> None:
        self._use_case = use_case

    def execute(self, request: NetworkRequest) -> NetworkResponse:
        calculation: _Calculation
        if request.topology == "star":
            from app.application.calculate_star import _StarCalculation

            calculation = _StarCalculation(self._use_case, request)
        elif request.topology == "cnc":
            from app.application.calculate_cnc import _CncCalculation

            calculation = _CncCalculation(self._use_case, request)
        elif request.topology == "mesh":
            from app.application.calculate_mesh import _MeshCalculation

            calculation = _MeshCalculation(self._use_case, request)
        else:
            calculation = _Calculation(self._use_case, request)
        if request.task == "fill_transponder":
            point, _ = calculation.fill()
        else:
            point = calculation.plan([link.carrier.information_rate_mbps or 0.0 for link in calculation.links])
        return calculation.response(point)


def _kind(source: str) -> str:
    return source if source in ("balanced", "spare_power", "power_limited") else "balanced"


def _operating_point_note(totals: TransponderTotals) -> str:
    text = {
        "balanced": "the carriers take all the PEB budget of the network",
        "spare_power": "the carriers need less power than the network is entitled to at this back-off; the load is light",
        "power_limited": "the carriers need more power than the network is entitled to at the highest drive",
        "given": "back-off typed by the user",
    }[totals.operating_point]
    return f"Transponder operating point: OBO {totals.obo_db:.2f} dB, IBO {totals.ibo_db:.2f} dB: {text}."
