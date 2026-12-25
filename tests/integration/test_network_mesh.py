"""The mesh network (phase 7.3): every remote i → remote j pair is an ordinary single-carrier budget.

One-hop mode: the margin matrix, the worst pair, the loading of the transponder with K simultaneous carriers;
a mesh of one pair is the ordinary budget. Via the HUB: two independent hops (the noise does not accumulate),
the margin of the pair is the worst of the hops, the availability is their product, the delay is the sum of the
four earth–satellite paths of the real geometry, the rate is the minimum of the hops.
"""
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies import get_network
from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.application.calculate_network import CalculateNetwork
from app.application.network_links import link_request
from app.calculations.geometry import LIGHT_SPEED_KM_S, calculate_link_geometry
from app.domain.propagation import ItuPropagationModel
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog
from app.main import app
from app.schemas.network import NetworkRequest

SAT_LON = 42.0
TRANSPONDER = {"sfd_reference_dbw_m2": -85.0, "g_over_t_uplink_db_k": 2.5, "eirp_saturation_dbw": 49.0, "bandwidth_mhz": 36.0}

VSAT1 = {"name": "VSAT-1", "latitude_deg": 6.0, "longitude_deg": 37.0, "antenna_diameter_m": 0.9, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5}
VSAT2 = {"name": "VSAT-2", "latitude_deg": 8.0, "longitude_deg": 40.0, "antenna_diameter_m": 0.75, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5}
VSAT3 = {"name": "VSAT-3", "latitude_deg": 4.0, "longitude_deg": 33.0, "antenna_diameter_m": 1.2, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5}
HUB = {"name": "HUB", "latitude_deg": 5.0, "longitude_deg": 35.0, "antenna_diameter_m": 3.7, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5, "station_type": "HUB"}
# explicit altitudes: the delay of the via_hub pair is checked against the real geometry, without the P.1511 map
ALT = 120.0
VSAT1_ALT = dict(VSAT1, altitude_m=ALT)
VSAT2_ALT = dict(VSAT2, altitude_m=ALT)
HUB_ALT = dict(HUB, altitude_m=ALT)

QPSK_3_4 = ("QPSK", "3/4")


def carrier(rate, modcod=None):
    data = {"standard": "DVB-S2", "information_rate_mbps": rate}
    if modcod is not None:
        data.update(modulation=modcod[0], fec_rate=modcod[1])
    return data


def mesh_data(mode="one_hop", stations=None, pairs=None, modcod=None, task="rates_given"):
    """Remotes (and the HUB for via_hub); `pairs` are the remote → remote links of the mesh."""
    if stations is None:
        stations = [HUB, VSAT1, VSAT2, VSAT3] if mode == "via_hub" else [VSAT1, VSAT2, VSAT3]
    links = [{"source": source, "destination": destination, "carrier": carrier(2.0, modcod)} for source, destination in pairs]
    return {
        "topology": "mesh",
        "task": task,
        "mesh_mode": mode,
        "hub": "HUB" if mode == "via_hub" else None,
        "satellite": {"longitude_deg": SAT_LON, "transponder": TRANSPONDER},
        "stations": stations,
        "links": links,
        "availability": {"overall_pct": 99.5},
    }


@pytest.fixture(scope="module")
def budget_use_case():
    return CalculateCarrierBudget(ItuPropagationModel, Dvbs2Catalog(), extended_catalog=Dvbs2xCatalog())


@pytest.fixture(scope="module")
def network(budget_use_case):
    return CalculateNetwork(budget_use_case)


def calculate(network, data):
    return network.execute(NetworkRequest.model_validate(data))


@pytest.fixture(scope="module")
def triangle(network):
    """Three remotes, three pairs — the full one-hop mesh."""
    return calculate(
        network,
        mesh_data(pairs=[("VSAT-1", "VSAT-2"), ("VSAT-2", "VSAT-3"), ("VSAT-1", "VSAT-3")], modcod=QPSK_3_4),
    )


@pytest.fixture(scope="module")
def via_hub(network):
    """HUB + two remotes, one pair relayed by the HUB as two independent hops."""
    return calculate(
        network,
        mesh_data(
            mode="via_hub",
            stations=[HUB_ALT, VSAT1_ALT, VSAT2_ALT],
            pairs=[("VSAT-1", "VSAT-2")],
            modcod=QPSK_3_4,
        ),
    )


class TestOneHop:
    def test_the_margin_matrix_and_the_worst_pair(self, triangle):
        mesh = triangle.mesh
        assert mesh.mode == "one_hop"
        assert [pair.direction for pair in mesh.pairs] == ["VSAT-1 → VSAT-2", "VSAT-2 → VSAT-3", "VSAT-1 → VSAT-3"]
        for pair, row in zip(mesh.pairs, triangle.rows, strict=True):
            assert pair.margin_db == pytest.approx(row.margin_db, abs=1e-6)
            assert pair.availability_pct == pytest.approx(row.overall_availability_pct, abs=1e-6)
            assert pair.hops == [pair.direction]
        margins = [row.margin_db for row in triangle.rows]
        assert mesh.worst_pair == [row.direction for row in triangle.rows][margins.index(min(margins))]

    def test_the_loading_with_k_simultaneous_carriers(self, triangle):
        t = triangle.transponder
        assert triangle.mesh.simultaneous_carriers == 3  # K: all the pairs transmit at the same time
        assert t.carriers == 3
        assert t.used_bandwidth_mhz == pytest.approx(sum(row.allocated_bandwidth_mhz for row in triangle.rows), abs=0.01)
        assert t.used_peb_mhz == pytest.approx(sum(row.peb_mhz for row in triangle.rows), abs=0.05)

    def test_the_network_works(self, triangle):
        assert triangle.network_works
        assert all(pair.link_works for pair in triangle.mesh.pairs)


class TestOnePairIsTheOrdinaryBudget:
    """K = 1: a mesh of a single pair is one ordinary budget (the lone carrier of the transponder)."""

    @pytest.fixture(scope="module")
    def single(self, network):
        return calculate(network, mesh_data(pairs=[("VSAT-1", "VSAT-2")], modcod=QPSK_3_4))

    @pytest.fixture(scope="module")
    def plain(self, budget_use_case, single):
        request = NetworkRequest.model_validate(mesh_data(pairs=[("VSAT-1", "VSAT-2")], modcod=QPSK_3_4))
        transponder = request.satellite.transponder.model_copy(update={"carriers": 1})
        budget = link_request(request, request.links[0], QPSK_3_4, transponder, 2.0)
        return budget_use_case.execute(budget)

    def test_one_carrier_in_the_transponder(self, single):
        assert single.transponder.carriers == 1
        assert single.mesh.simultaneous_carriers == 1

    def test_the_same_row_as_the_plain_budget(self, single, plain):
        row = single.rows[0]
        assert row.hpa_power_w == pytest.approx(plain.station_power.hpa_power_w, rel=1e-3)
        assert row.allocated_bandwidth_mhz == pytest.approx(plain.space_segment.allocated_bandwidth_mhz, abs=0.01)
        assert row.peb_mhz == pytest.approx(plain.space_segment.power_equivalent_bandwidth_mhz, abs=0.05)
        assert row.information_rate_mbps == pytest.approx(plain.space_segment.information_rate_mbps, abs=1e-3)
        assert row.margin_db == pytest.approx(min(c.end_to_end.excess_margin_db for c in plain.cases), abs=0.05)
        assert row.overall_availability_pct == pytest.approx(plain.space_segment.overall_availability_pct, abs=1e-6)

    def test_the_same_pair_summary_as_the_hop(self, single, plain):
        pair = single.mesh.pairs[0]
        assert pair.margin_db == pytest.approx(min(c.end_to_end.excess_margin_db for c in plain.cases), abs=0.05)
        assert pair.delay_ms == pytest.approx((plain.uplink_general.delay_s + plain.downlink_general.delay_s) * 1000.0, abs=0.5)

    def test_k1_is_exactly_the_one_carrier_budget(self, single, plain):
        assert single.links == [plain]
        assert single.transponder.carriers == 1


class TestPairInTheSharedTransponderIsAnOrdinaryBudget:
    """Every pair of a multi-pair one-hop mesh is the plain budget with carriers = K at the operating point of the mesh."""

    def test_two_pairs_equal_two_plain_budgets_with_two_carriers(self, budget_use_case, network):
        data = mesh_data(pairs=[("VSAT-1", "VSAT-2"), ("VSAT-2", "VSAT-1")], modcod=QPSK_3_4)
        data["satellite"]["transponder"]["obo_total_db"] = 3.0
        response = calculate(network, data)
        request = NetworkRequest.model_validate(data)
        assert response.transponder.carriers == 2
        for i, link in enumerate(request.links):
            transponder = request.satellite.transponder.model_copy(update={"carriers": 2})
            plain = budget_use_case.execute(link_request(request, link, QPSK_3_4, transponder, 2.0))
            assert response.links[i] == plain
            assert response.mesh.pairs[i].margin_db == pytest.approx(min(c.end_to_end.excess_margin_db for c in plain.cases), abs=1e-9)

    def test_fill_transponder_finds_the_rates_of_a_one_hop_mesh(self, network):
        data = mesh_data(
            pairs=[("VSAT-1", "VSAT-2"), ("VSAT-2", "VSAT-3"), ("VSAT-1", "VSAT-3")],
            task="fill_transponder",
        )
        data["free_bandwidth_mhz"] = 18.0
        response = calculate(network, data)
        assert response.task == "fill_transponder"
        assert response.mesh.simultaneous_carriers == 3
        assert response.transponder.used_bandwidth_pct <= 100.0 + 1e-2
        assert response.network_works
        assert all(pair.information_rate_mbps > 0 for pair in response.mesh.pairs)


class TestViaHub:
    def test_every_pair_is_two_independent_hops(self, via_hub):
        mesh = via_hub.mesh
        assert mesh.mode == "via_hub"
        assert [pair.direction for pair in mesh.pairs] == ["VSAT-1 → VSAT-2"]
        pair = mesh.pairs[0]
        assert pair.hops == ["VSAT-1 → HUB", "HUB → VSAT-2"]
        assert [row.direction for row in via_hub.rows] == pair.hops
        assert len(via_hub.links) == 2  # the full budget of every hop

    def test_the_margin_is_the_worst_of_the_hops(self, via_hub):
        pair = via_hub.mesh.pairs[0]
        hop_margins = [row.margin_db for row in via_hub.rows]
        assert pair.margin_db == pytest.approx(min(hop_margins), abs=1e-6)
        assert all(pair.margin_db <= margin + 1e-9 for margin in hop_margins)

    def test_the_availability_is_the_product_of_the_hops(self, via_hub):
        pair = via_hub.mesh.pairs[0]
        first, second = (row.overall_availability_pct for row in via_hub.rows)
        assert pair.availability_pct == pytest.approx(first * second / 100.0, abs=1e-3)
        assert pair.availability_pct < min(first, second)

    def test_the_delay_is_the_sum_of_the_four_earth_satellite_paths(self, via_hub):
        """remote → sat, sat → HUB, HUB → sat, sat → remote: the real slant ranges of the geometry."""
        pair = via_hub.mesh.pairs[0]

        def leg_delay_ms(station):
            geometry = calculate_link_geometry(
                station["latitude_deg"], station["longitude_deg"], SAT_LON, station_alt_km=station["altitude_m"] / 1000.0
            )
            return geometry.slant_range_km / LIGHT_SPEED_KM_S * 1000.0

        expected = leg_delay_ms(VSAT1_ALT) + leg_delay_ms(HUB_ALT) + leg_delay_ms(HUB_ALT) + leg_delay_ms(VSAT2_ALT)
        assert pair.delay_ms == pytest.approx(expected, abs=0.5)

    def test_the_hop_budgets_carry_the_same_paths(self, via_hub):
        first, second = via_hub.links
        expected = (
            first.uplink_general.delay_s
            + first.downlink_general.delay_s
            + second.uplink_general.delay_s
            + second.downlink_general.delay_s
        ) * 1000.0
        assert via_hub.mesh.pairs[0].delay_ms == pytest.approx(expected, abs=1e-3)

    def test_the_rate_is_the_minimum_of_the_hops(self, via_hub):
        pair = via_hub.mesh.pairs[0]
        assert pair.information_rate_mbps == pytest.approx(min(row.information_rate_mbps for row in via_hub.rows), abs=1e-3)

    def test_every_pair_is_two_carriers_in_the_transponder(self, network):
        response = calculate(
            network,
            mesh_data(
                mode="via_hub",
                stations=[HUB, VSAT1, VSAT2, VSAT3],
                pairs=[("VSAT-1", "VSAT-2"), ("VSAT-2", "VSAT-3")],
                modcod=QPSK_3_4,
            ),
        )
        assert response.mesh.simultaneous_carriers == 4  # K = 2 carriers per pair
        assert response.transponder.carriers == 4
        assert [pair.hops for pair in response.mesh.pairs] == [
            ["VSAT-1 → HUB", "HUB → VSAT-2"],
            ["VSAT-2 → HUB", "HUB → VSAT-3"],
        ]
        assert response.network_works

    def test_the_note_explains_the_mode(self, via_hub):
        assert any("two independent hops" in note for note in via_hub.notes)


class TestValidation:
    def test_via_hub_needs_an_existing_hub(self):
        data = mesh_data(mode="via_hub", stations=[HUB, VSAT1, VSAT2], pairs=[("VSAT-1", "VSAT-2")])
        data["hub"] = None
        with pytest.raises(ValidationError, match="hub"):
            NetworkRequest.model_validate(data)

    def test_via_hub_links_are_the_remote_pairs(self):
        data = mesh_data(mode="via_hub", stations=[HUB, VSAT1, VSAT2], pairs=[("VSAT-1", "HUB")])
        with pytest.raises(ValidationError, match="remote → remote pairs"):
            NetworkRequest.model_validate(data)

    def test_fill_transponder_is_not_offered_for_via_hub_yet(self):
        data = mesh_data(
            mode="via_hub", stations=[HUB, VSAT1, VSAT2], pairs=[("VSAT-1", "VSAT-2")], task="fill_transponder"
        )
        data["links"][0]["carrier"].pop("information_rate_mbps")
        with pytest.raises(ValidationError, match="fill_transponder"):
            NetworkRequest.model_validate(data)

    def test_the_one_hop_mesh_has_no_hub(self):
        data = mesh_data(pairs=[("VSAT-1", "VSAT-2")])
        data["hub"] = "HUB"
        with pytest.raises(ValidationError, match="star topology and by the mesh"):
            NetworkRequest.model_validate(data)

    def test_mesh_mode_is_only_for_the_mesh(self):
        data = mesh_data(pairs=[("VSAT-1", "VSAT-2")])
        data["topology"] = "point_to_point"
        data["stations"] = [VSAT1, VSAT2]
        data["mesh_mode"] = "via_hub"
        with pytest.raises(ValidationError, match="mesh_mode"):
            NetworkRequest.model_validate(data)

    def test_acm_is_only_for_the_star_outbound(self):
        data = mesh_data(pairs=[("VSAT-1", "VSAT-2")])
        data["links"][0]["mode"] = "ACM"
        with pytest.raises(ValidationError, match="ACM"):
            NetworkRequest.model_validate(data)

    def test_a_pair_needs_two_different_stations(self):
        data = mesh_data(pairs=[("VSAT-1", "VSAT-1")])
        with pytest.raises(ValidationError, match="two different stations"):
            NetworkRequest.model_validate(data)


class TestMeshHttpApi:
    @pytest.fixture
    def client(self, network):
        app.dependency_overrides[get_network] = lambda: network
        try:
            yield TestClient(app)
        finally:
            app.dependency_overrides.clear()

    def test_post_network_calculate_mesh_one_hop(self, client):
        response = client.post(
            "/api/v1/network/calculate",
            json=mesh_data(pairs=[("VSAT-1", "VSAT-2")], modcod=QPSK_3_4),
        )
        assert response.status_code == 200
        body = response.json()
        assert body["topology"] == "mesh"
        assert body["mesh"]["mode"] == "one_hop"
        assert body["mesh"]["simultaneous_carriers"] == 1
        assert body["mesh"]["pairs"][0]["direction"] == "VSAT-1 → VSAT-2"

    def test_post_network_calculate_mesh_via_hub(self, client):
        response = client.post(
            "/api/v1/network/calculate",
            json=mesh_data(
                mode="via_hub",
                stations=[HUB_ALT, VSAT1_ALT, VSAT2_ALT],
                pairs=[("VSAT-1", "VSAT-2")],
                modcod=QPSK_3_4,
            ),
        )
        assert response.status_code == 200
        body = response.json()
        assert body["mesh"]["mode"] == "via_hub"
        assert body["mesh"]["pairs"][0]["hops"] == ["VSAT-1 → HUB", "HUB → VSAT-2"]

    def test_post_network_calculate_invalid_mesh_is_422(self, client):
        data = mesh_data(mode="via_hub", stations=[HUB, VSAT1, VSAT2], pairs=[("VSAT-1", "VSAT-2")])
        data["hub"] = None
        response = client.post("/api/v1/network/calculate", json=data)
        assert response.status_code == 422
