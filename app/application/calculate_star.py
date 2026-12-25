"""Star network: one shared HUB outbound (CCM or ACM) and one SCPC inbound per remote."""
import itertools
import math

from app.application.calculate_network import (
    BALANCE_TOLERANCE,
    EXHAUSTIVE_LIMIT,
    FULL,
    LIMIT_TOLERANCE,
    _Calculation,
    _Point,
    _Table,
)
from app.application.network_links import link_request
from app.domain.waveform import ModCod
from app.schemas.budget import BudgetRequest, BudgetResponse
from app.schemas.network import (
    BucSummary,
    NetworkResponse,
    StarAcm,
    StarAcmRow,
    StationBuc,
    TransponderTotals,
)


class _StarCalculation(_Calculation):
    """The outbound is expanded per remote for the budgets, but counted once in the transponder."""

    def __post_init__(self) -> None:
        hub = self.network.hub
        assert hub is not None
        outbound = next(link for link in self.network.links if link.source == hub and link.destination == "*")
        remotes = [station.name for station in self.network.stations if station.name != hub]
        self.remote_count = len(remotes)
        expanded = [outbound.model_copy(update={"destination": remote}) for remote in remotes]
        expanded.extend(link for link in self.network.links if link is not outbound)
        self.network = self.network.model_copy(update={"links": expanded})
        super().__post_init__()
        physical_carriers = 1 + len(self.network.links) - self.remote_count
        self.carriers = max(physical_carriers, 3) if self.partial else physical_carriers

    def rates(self) -> list[float]:
        return [link.carrier.information_rate_mbps or 0.0 for link in self.links]

    def _budget(self, i: int, modcod: ModCod, rate: float, obo_db: float | None, split: float | None = None) -> BudgetRequest:
        link = self.links[i]
        if i < self.remote_count and link.mode == "ACM":
            return link_request(
                self.network, link, (modcod.modulation, modcod.fec_rate), self._transponder(obo_db), None, split
            )
        return super()._budget(i, modcod, rate, obo_db, split)

    def _group_tables(self, rates: list[float], obo_db: float | None) -> list[_Table]:
        tables = [self._table(i, rates[i], obo_db) for i in range(self.n)]
        outbound = tables[: self.remote_count]
        candidates = outbound[0].candidates
        bandwidth = [max(table.bandwidth_mhz[j] for table in outbound) for j in range(len(candidates))]
        peb = [max(table.peb_mhz[j] for table in outbound) for j in range(len(candidates))]
        return [_Table(candidates, bandwidth, peb), *tables[self.remote_count :]]

    @staticmethod
    def _feasible(table: _Table) -> list[int]:
        return [
            j
            for j in range(len(table.candidates))
            if math.isfinite(table.peb_mhz[j]) and math.isfinite(table.bandwidth_mhz[j])
        ]

    def _check_feasible(self, tables: list[_Table], feasible: list[list[int]]) -> None:
        outbound = feasible[0]
        limit = self.limits[0] if self.apply_limits else None
        if not outbound and limit is not None and self.least_power.get(0, math.inf) > limit * LIMIT_TOLERANCE:
            raise ValueError(f"The shared outbound needs at least {self.least_power[0]:.1f} W of HPA power; the HUB BUC limit is {limit:g} W")
        if not outbound:
            raise ValueError("No single ModCod closes the outbound to every remote at this rate and availability" + (f": {self.last_error}" if self.last_error else ""))
        for group, indices in enumerate(feasible[1:], start=1):
            i = self.remote_count + group - 1
            if not indices:
                link = self.links[i]
                raise ValueError(f"No ModCod closes the direction {link.source} → {link.destination} at this rate and availability")

    def _choose(self, rates: list[float], obo_db: float | None) -> list[ModCod]:
        tables = self._group_tables(rates, obo_db)
        feasible = [self._feasible(table) for table in tables]
        self._check_feasible(tables, feasible)

        def key(chosen: tuple[int, ...]) -> tuple[float, float]:
            band = sum(table.bandwidth_mhz[j] for table, j in zip(tables, chosen, strict=True))
            power = sum(table.peb_mhz[j] for table, j in zip(tables, chosen, strict=True))
            return (round(max(band, power) / self.free_mhz, 9), (band + power) / self.free_mhz)

        if math.prod(len(indices) for indices in feasible) <= EXHAUSTIVE_LIMIT:
            best = min(itertools.product(*feasible), key=key)
        else:
            best = tuple(self._crossing(table, indices) for table, indices in zip(tables, feasible, strict=True))
            improved = True
            while improved:
                improved = False
                for group, indices in enumerate(feasible):
                    for j in indices:
                        trial = best[:group] + (j,) + best[group + 1 :]
                        if key(trial) < key(best):
                            best, improved = trial, True
        grouped = [table.candidates[j] for table, j in zip(tables, best, strict=True)]
        chosen = [grouped[0]] * self.remote_count + grouped[1:]
        outbound = self.links[0]
        if outbound.carrier.modulation is None:
            self.notes.append(
                f"{outbound.source} → *: shared ModCod {grouped[0].modulation} {grouped[0].fec_rate} "
                f"({outbound.carrier.standard}), AUTO; it closes every remote"
            )
        for link, modcod in zip(self.links[self.remote_count :], grouped[1:], strict=True):
            if link.carrier.modulation is None:
                self.notes.append(f"{link.source} → {link.destination}: ModCod {modcod.modulation} {modcod.fec_rate} ({link.carrier.standard}), AUTO")
        return chosen

    def _used_peb(self, responses: list[BudgetResponse]) -> float:
        outbound = max(response.space_segment.power_equivalent_bandwidth_mhz for response in responses[: self.remote_count])
        return outbound + sum(response.space_segment.power_equivalent_bandwidth_mhz for response in responses[self.remote_count :])

    def _used_bandwidth(self, responses: list[BudgetResponse]) -> float:
        outbound = responses[0].space_segment.allocated_bandwidth_mhz
        return outbound + sum(response.space_segment.allocated_bandwidth_mhz for response in responses[self.remote_count :])

    def _sized(
        self, modcods: list[ModCod], rates: list[float], obo_db: float | None, exact: bool
    ) -> tuple[list[BudgetResponse], float] | None:
        responses = []
        for i, (modcod, rate) in enumerate(zip(modcods, rates, strict=True)):
            response = self._exact(i, modcod, rate, obo_db) if exact else self._fast(i, modcod, rate, obo_db)
            if response is None:
                return None
            responses.append(response)
        return responses, self._used_peb(responses) / self.free_mhz

    def _totals(self, base: TransponderTotals, responses: list[BudgetResponse], kind: str) -> TransponderTotals:
        used_bw = self._used_bandwidth(responses)
        used_peb = self._used_peb(responses)
        bw_pct = used_bw / self.free_mhz * 100.0
        peb_pct = used_peb / self.free_mhz * 100.0
        larger = max(bw_pct, peb_pct)
        limited_by = "Balanced" if larger <= 0 or abs(bw_pct - peb_pct) <= BALANCE_TOLERANCE * larger else ("Bandwidth" if bw_pct > peb_pct else "Power")
        return base.model_copy(
            update={
                "carriers": 1 + len(responses) - self.remote_count,
                "used_bandwidth_mhz": used_bw,
                "used_bandwidth_pct": bw_pct,
                "used_peb_mhz": used_peb,
                "used_peb_pct": peb_pct,
                "limited_by": limited_by,
                "operating_point": kind,
            }
        )

    @staticmethod
    def _buc(base: BucSummary, hub: str) -> BucSummary:
        stations = [
            StationBuc(**{**station.model_dump(), "carriers": 1}) if station.station == hub else station
            for station in base.stations
        ]
        return base.model_copy(update={"stations": stations})

    def response(self, point: _Point) -> NetworkResponse:
        base = super().response(point)
        totals = self._totals(base.transponder, point.responses, point.kind)
        hub = self.network.hub
        assert hub is not None
        works = all(row.link_works for row in base.rows) and totals.used_bandwidth_pct <= 100.0 * FULL and totals.used_peb_pct <= 100.0 * FULL
        acm = self._acm(point) if self.links[0].mode == "ACM" else None
        notes = list(base.notes)
        if acm is not None:
            notes.append(
                f"ACM outbound: symbol rate {acm.symbol_rate_msps:g} Msym/s, guaranteed mean throughput {acm.throughput_mbps:.3f} Mbit/s; "
                "the ModCod is selected per remote from the clear-sky and worst-rain Es/(N0+I0)."
            )
        return base.model_copy(
            update={
                "transponder": totals,
                "buc": self._buc(base.buc, hub),
                "acm": acm,
                "notes": notes,
                "network_works": works,
            }
        )

    def _acm(self, point: _Point) -> StarAcm:
        rows = []
        for i in range(self.remote_count):
            response = point.responses[i]
            clear = next(case for case in response.cases if case.name == "Clear")
            rain = [case for case in response.cases if case.name != "Clear"]
            clear_cni = clear.end_to_end.net_es_over_nio_db
            availability_cni = min(case.end_to_end.net_es_over_nio_db for case in rain)
            peak = self._best_acm_modcod(response, clear_cni)
            guaranteed = self._best_acm_modcod(response, availability_cni)
            rows.append(
                StarAcmRow(
                    station=self.links[i].destination,
                    peak_modcod=f"{peak.modulation} {peak.fec_rate}",
                    guaranteed_modcod=f"{guaranteed.modulation} {guaranteed.fec_rate}",
                    peak_efficiency_bps_hz=self._acm_efficiency(peak),
                    guaranteed_efficiency_bps_hz=self._acm_efficiency(guaranteed),
                    clear_cni_db=clear_cni,
                    availability_cni_db=availability_cni,
                )
            )
        symbol_rate = point.responses[0].space_segment.symbol_rate_msps
        throughput = symbol_rate * sum(row.guaranteed_efficiency_bps_hz for row in rows) / len(rows)
        return StarAcm(rows=rows, throughput_mbps=throughput, symbol_rate_msps=symbol_rate)

    def _acm_efficiency(self, modcod: ModCod) -> float:
        overhead = self.links[0].carrier.overhead_pct or 0.0
        return modcod.spectral_efficiency / (1.0 + overhead / 100.0)

    def _best_acm_modcod(self, response: BudgetResponse, available_db: float) -> ModCod:
        carrier = self.links[0].carrier
        losses = response.cases[0].end_to_end.implementation_loss_db
        candidates = []
        for modcod in self._candidates(0):
            if carrier.required_es_n0_db is not None:
                required = carrier.required_es_n0_db
            elif carrier.required_eb_n0_db is not None:
                required = carrier.required_eb_n0_db + 10.0 * math.log10(modcod.spectral_efficiency)
            else:
                required = modcod.ideal_es_n0_db
            if required + losses <= available_db + 1e-9:
                candidates.append(modcod)
        if not candidates:
            raise ValueError(f"No ACM ModCod closes the outbound to {response.cases[0].name} at the available Es/(N0+I0)")
        return max(candidates, key=lambda modcod: modcod.spectral_efficiency)
