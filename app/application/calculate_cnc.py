"""Carrier-in-carrier (7.4): the pair A ↔ B on ONE frequency in one transponder.

The pair shares the band: the transponder bandwidth counts ONCE (the wider of the two allocated bands, they
overlap), the power is the SUM of the two carriers (their PEBs). Every direction is an ordinary budget with the
CnC flag on: the level ratio r is the partner's satellite EIRP minus own at the demodulator input (the budget
levels, clear sky), so the two budgets are coupled and solved together by iteration until the EIRPs converge
(usually two passes: AUTO equal levels, then the partner's real level). The CDM-760 degradation Δ(r) sits in
each budget on top of the required Es/N0; with r outside ±7 dB (or the symbol rate ratio above 3:1, or the
loop-back delay outside 0–300 ms) the budget is CnC-unsupported: its `link_works` is false and the network does
not work — a validity note and a network note, not an input error. With ONE direction there is no pair: no CnC
flags are set and the network equals the ordinary point-to-point budget.
"""
import math

from app.application.calculate_network import BALANCE_TOLERANCE, FULL, _Calculation, _Point
from app.application.network_links import link_request
from app.domain.waveform import ModCod
from app.schemas.budget import BudgetRequest, BudgetResponse
from app.schemas.network import CncDirection, CncSummary, NetworkResponse, TransponderTotals

CNC_EIRP_TOLERANCE_DB = 0.005  # the coupled budgets converge when the partner EIRP stops moving
CNC_MAX_ITERATIONS = 6


class _CncCalculation(_Calculation):
    def __post_init__(self) -> None:
        super().__post_init__()
        sources = {link.source for link in self.links}
        destinations = {link.destination for link in self.links}
        self.pair = (
            self.n == 2
            and sources == destinations
            and self.links[0].source == self.links[1].destination
            and self.links[0].destination == self.links[1].source
        )
        # the partner's level by direction index: satellite EIRP of its carrier (clear sky, dBW) and symbol rate (Msym/s)
        self._cnc_other: dict[int, tuple[float | None, float | None]] = {}

    def _budget(self, i: int, modcod: ModCod, rate: float, obo_db: float | None, split: float | None = None) -> BudgetRequest:
        budget = super()._budget(i, modcod, rate, obo_db, split)
        if not self.pair:
            return budget
        other_eirp_dbw, other_symbol_rate_msps = self._cnc_other.get(i, (None, None))
        carrier = budget.carrier.model_copy(
            update={
                "carrier_in_carrier": True,
                "cnc_other_downlink_eirp_dbw": other_eirp_dbw,
                "cnc_other_symbol_rate_msps": other_symbol_rate_msps,
            }
        )
        return budget.model_copy(update={"carrier": carrier})

    def _sized(self, modcods: list[ModCod], rates: list[float], obo_db: float | None, exact: bool) -> tuple[list[BudgetResponse], float] | None:
        """Both carriers sized together: the partner's level iterates until the EIRPs converge."""
        if not self.pair:
            return super()._sized(modcods, rates, obo_db, exact)
        responses: list[BudgetResponse] = []
        for _ in range(CNC_MAX_ITERATIONS):
            sized = super()._sized(modcods, rates, obo_db, exact)
            if sized is None:
                return None
            responses = sized[0]
            found = {
                i: (response.cases[0].downlink.eirp_per_carrier_dbw, response.space_segment.symbol_rate_msps)
                for i, response in enumerate(responses)
            }
            delta = max(
                (abs(found[i][0] - previous[0]) for i, previous in self._cnc_other.items() if previous[0] is not None),
                default=math.inf,
            )
            self._cnc_other = {i: found[1 - i] for i in range(self.n)}
            if delta < CNC_EIRP_TOLERANCE_DB:
                break
        return responses, sum(r.space_segment.power_equivalent_bandwidth_mhz for r in responses) / self.free_mhz

    @staticmethod
    def _used_bandwidth(responses: list[BudgetResponse]) -> float:
        """ONE frequency: the band of the pair is the wider of the two carriers, not the sum."""
        return max(response.space_segment.allocated_bandwidth_mhz for response in responses)

    def _totals(self, base: TransponderTotals, responses: list[BudgetResponse], kind: str) -> TransponderTotals:
        used_bw = self._used_bandwidth(responses)
        used_peb = sum(r.space_segment.power_equivalent_bandwidth_mhz for r in responses)
        bw_pct = used_bw / self.free_mhz * 100.0
        peb_pct = used_peb / self.free_mhz * 100.0
        larger = max(bw_pct, peb_pct)
        limited_by = "Balanced" if larger <= 0 or abs(bw_pct - peb_pct) <= BALANCE_TOLERANCE * larger else ("Bandwidth" if bw_pct > peb_pct else "Power")
        return base.model_copy(
            update={
                "carriers": len(responses),
                "used_bandwidth_mhz": used_bw,
                "used_bandwidth_pct": bw_pct,
                "used_peb_mhz": used_peb,
                "used_peb_pct": peb_pct,
                "limited_by": limited_by,
                "operating_point": kind,
            }
        )

    def _cnc_summary(self, point: _Point) -> CncSummary:
        """The comparison with the plain duplex: the same two carriers without CnC, in parallel.

        The reference direction runs at the SAME HPA power the CnC direction was sized for: the margin
        difference is then exactly the CnC degradation — the price of the pair in dB.
        """
        duplex_bandwidth = 0.0
        directions = []
        for i, (link, response, modcod) in enumerate(zip(self.links, point.responses, point.modcods, strict=True)):
            rate = link.carrier.information_rate_mbps or 0.0
            source = self._source(i)
            reference_network = self.network.model_copy(
                update={
                    "stations": [
                        station.model_copy(update={"hpa_power_w": response.station_power.hpa_power_w})
                        if station.name == source.name
                        else station
                        for station in self.network.stations
                    ]
                }
            )
            budget = link_request(
                reference_network,
                self.links[i],
                (modcod.modulation, modcod.fec_rate),
                self._transponder(None if self.fixed_point else point.obo_db),
                rate,
                response.derived.uplink_availability_pct,
            )
            reference = self._evaluate(budget)
            if reference is None:
                continue
            duplex_bandwidth += reference.space_segment.allocated_bandwidth_mhz
            clear = next(case for case in response.cases if case.name == "Clear").end_to_end
            assert clear.cnc_level_ratio_db is not None and clear.cnc_degradation_db is not None
            directions.append(
                CncDirection(
                    direction=f"{link.source} → {link.destination}",
                    level_ratio_db=clear.cnc_level_ratio_db,
                    degradation_db=clear.cnc_degradation_db,
                    margin_db=min(c.end_to_end.excess_margin_db for c in response.cases),
                    margin_plain_db=min(c.end_to_end.excess_margin_db for c in reference.cases),
                )
            )
        cnc_bandwidth = self._used_bandwidth(point.responses)
        saving = duplex_bandwidth - cnc_bandwidth
        return CncSummary(
            directions=directions,
            duplex_bandwidth_mhz=duplex_bandwidth,
            cnc_bandwidth_mhz=cnc_bandwidth,
            bandwidth_saving_mhz=saving,
            bandwidth_saving_pct=saving / duplex_bandwidth * 100.0 if duplex_bandwidth > 0 else 0.0,
        )

    def response(self, point: _Point) -> NetworkResponse:
        base = super().response(point)
        totals = self._totals(base.transponder, point.responses, point.kind)
        cnc = self._cnc_summary(point) if self.pair else None
        works = (
            all(row.link_works for row in base.rows)
            and totals.used_bandwidth_pct <= 100.0 * FULL
            and totals.used_peb_pct <= 100.0 * FULL
        )
        notes = list(base.notes)
        if cnc is not None:
            notes.append(
                f"CnC: the pair works on ONE frequency, the transponder bandwidth counts once "
                f"({totals.used_bandwidth_mhz:.2f} MHz against {cnc.duplex_bandwidth_mhz:.2f} MHz of the same pair as a plain "
                f"duplex, the saving is {cnc.bandwidth_saving_mhz:.2f} MHz, {cnc.bandwidth_saving_pct:.1f} %); "
                "the price is the CDM-760 degradation added to the required Es/N0 of each carrier."
            )
            unsupported = [
                row.direction
                for row, response in zip(base.rows, point.responses, strict=True)
                if any(note.code == "carrier.cnc_unsupported" for note in response.validity)
            ]
            if unsupported:
                notes.append(
                    "CnC не поддерживается: "
                    + ", ".join(unsupported)
                    + " (r вне ±7 дБ, отношение символьных скоростей больше 3:1 или задержка loop-back вне 0–300 мс); the network does not work"
                )
        return base.model_copy(update={"transponder": totals, "cnc": cnc, "notes": notes, "network_works": works})
