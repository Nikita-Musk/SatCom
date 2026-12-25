"""Mesh (7.3): every remote i → remote j pair is an ordinary single-carrier budget.

Two modes:
  * `one_hop` — the pair is a direct budget (small antennas on both sides). The margin matrix is the rows of
    the report, the worst pair is the one with the least margin, the loading of the transponder is counted
    with K = all the carriers (they are simultaneous);
  * `via_hub` — every pair is relayed by the HUB as two INDEPENDENT hops (remote → HUB, HUB → remote): the
    HUB demodulates and re-transmits, the noise does not accumulate. The pair margin is the worst of the two
    hops, the availability is their product, the delay is the sum of the four earth–satellite paths of the
    real geometry, the information rate is the smaller of the two hops. Every hop is a carrier in the shared
    transponder: K = 2 carriers per pair.
"""
import math

from app.application.calculate_network import _Calculation, _Point
from app.schemas.budget import BudgetResponse
from app.schemas.network import MeshPair, MeshSummary, NetworkResponse


class _MeshCalculation(_Calculation):
    def __post_init__(self) -> None:
        self.via_hub = self.network.mesh_mode == "via_hub"
        self._pair_ends = [(link.source, link.destination) for link in self.network.links]
        if self.via_hub:
            # every pair i → j is expanded into the two hops i → hub and hub → j (the hub is given by `hub`)
            hub = self.network.hub
            assert hub is not None
            expanded = []
            for link in self.network.links:
                expanded.append(link.model_copy(update={"destination": hub}))
                expanded.append(link.model_copy(update={"source": hub}))
            self.network = self.network.model_copy(update={"links": expanded})
        super().__post_init__()

    def _hops(self, responses: list[BudgetResponse], p: int) -> list[BudgetResponse]:
        if self.via_hub:
            return [responses[2 * p], responses[2 * p + 1]]
        return [responses[p]]

    def _mesh_summary(self, point: _Point) -> MeshSummary:
        hub = self.network.hub
        pairs = []
        for p, (source, destination) in enumerate(self._pair_ends):
            hops = self._hops(point.responses, p)
            if self.via_hub:
                assert hub is not None
                hop_directions = [f"{source} → {hub}", f"{hub} → {destination}"]
            else:
                hop_directions = [f"{source} → {destination}"]
            margins = [min(case.end_to_end.excess_margin_db for case in hop.cases) for hop in hops]
            availability = math.prod(hop.space_segment.overall_availability_pct for hop in hops) / 100.0 ** (len(hops) - 1)
            delay_ms = sum(hop.uplink_general.delay_s + hop.downlink_general.delay_s for hop in hops) * 1000.0
            pairs.append(
                MeshPair(
                    source=source,
                    destination=destination,
                    direction=f"{source} → {destination}",
                    hops=hop_directions,
                    margin_db=min(margins),
                    availability_pct=availability,
                    delay_ms=delay_ms,
                    information_rate_mbps=min(hop.space_segment.information_rate_mbps for hop in hops),
                    link_works=all(hop.link_works for hop in hops),
                )
            )
        worst = min(pairs, key=lambda pair: pair.margin_db)
        return MeshSummary(
            mode=self.network.mesh_mode,
            pairs=pairs,
            worst_pair=worst.direction,
            simultaneous_carriers=len(point.responses),
        )

    def response(self, point: _Point) -> NetworkResponse:
        base = super().response(point)
        mesh = self._mesh_summary(point)
        notes = list(base.notes)
        if self.via_hub:
            notes.append(
                "Mesh via the HUB: every pair i → j is two independent hops (i → HUB, HUB → j); the HUB demodulates and "
                "re-transmits, the noise does not accumulate: the pair margin is the worst of the hops, the availability is "
                "their product, the delay is the sum of the four earth–satellite paths of the real geometry, the rate is "
                "the smaller of the two hops; every hop is a carrier in the shared transponder (K = 2 per pair)"
            )
        else:
            notes.append(
                f"Mesh one-hop: every pair is a direct budget; the loading of the transponder is counted with K = "
                f"{mesh.simultaneous_carriers} simultaneous carriers; the worst pair is {mesh.worst_pair} "
                f"(margin {min(pair.margin_db for pair in mesh.pairs):.2f} dB)"
            )
        works = base.network_works and all(pair.link_works for pair in mesh.pairs)
        return base.model_copy(update={"mesh": mesh, "notes": notes, "network_works": works})
