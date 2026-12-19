"""The network calculation, star topology (phase 7.1): HUB + remotes, outbound shared carrier (CCM/ACM), inbound SCPC."""
import pytest
from pydantic import ValidationError

from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.application.calculate_network import CalculateNetwork
from app.domain.propagation import ItuPropagationModel
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog
from app.schemas.network import NetworkRequest

TRANSPONDER = {"sfd_reference_dbw_m2": -85.0, "g_over_t_uplink_db_k": 2.5, "eirp_saturation_dbw": 49.0, "bandwidth_mhz": 36.0}

HUB = {"name": "HUB", "latitude_deg": 5.0, "longitude_deg": 35.0, "antenna_diameter_m": 3.7, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5, "station_type": "HUB"}
VSAT1 = {"name": "VSAT-1", "latitude_deg": 6.0, "longitude_deg": 37.0, "antenna_diameter_m": 0.9, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5}
VSAT2 = {"name": "VSAT-2", "latitude_deg": 8.0, "longitude_deg": 40.0, "antenna_diameter_m": 0.75, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5}


def carrier(rate=None, modcod=None, symbol_rate=None, **extra):
    data = {"standard": "DVB-S2", **extra}
    if rate is not None:
        data["information_rate_mbps"] = rate
    if symbol_rate is not None:
        data["symbol_rate_msps"] = symbol_rate
    if modcod is not None:
        data.update(modulation=modcod[0], fec_rate=modcod[1])
    return data


def star_data(remotes=1, rate_out=4.0, rate_in=2.0, modcod_out=None, modcod_in=None, mode="CCM", symbol_rate=None, task="rates_given", **transponder):
    """HUB + N remotes: one outbound HUB → * (shared carrier) and one inbound SCPC per remote."""
    stations = [HUB, VSAT1, VSAT2][: remotes + 1]
    outbound = carrier(None if symbol_rate is not None else rate_out, modcod_out, symbol_rate=symbol_rate)
    links = [{"source": "HUB", "destination": "*", "carrier": outbound, "mode": mode}]
    links += [{"source": s["name"], "destination": "HUB", "carrier": carrier(rate_in, modcod_in)} for s in stations[1:]]
    return {
        "topology": "star",
        "task": task,
        "hub": "HUB",
        "satellite": {"longitude_deg": 42.0, "transponder": {**TRANSPONDER, **transponder}},
        "stations": stations,
        "links": links,
        "availability": {"overall_pct": 99.5},
    }


def p2p_data(rate_out=4.0, rate_in=2.0, modcod_out=None, modcod_in=None):
    """The same HUB and VSAT-1 as an ordinary point-to-point pair (the reference for the one-remote star)."""
    return {
        "topology": "point_to_point",
        "task": "rates_given",
        "satellite": {"longitude_deg": 42.0, "transponder": TRANSPONDER},
        "stations": [HUB, VSAT1],
        "links": [
            {"source": "HUB", "destination": "VSAT-1", "carrier": carrier(rate_out, modcod_out)},
            {"source": "VSAT-1", "destination": "HUB", "carrier": carrier(rate_in, modcod_in)},
        ],
        "availability": {"overall_pct": 99.5},
    }


@pytest.fixture(scope="module")
def network():
    return CalculateNetwork(CalculateCarrierBudget(ItuPropagationModel, Dvbs2Catalog(), extended_catalog=Dvbs2xCatalog()))


def calculate(network, data):
    return network.execute(NetworkRequest.model_validate(data))


@pytest.fixture(scope="module")
def one_remote(network):
    return calculate(network, star_data(remotes=1))


@pytest.fixture(scope="module")
def pair(network):
    return calculate(network, p2p_data())


@pytest.fixture(scope="module")
def two_remotes(network):
    return calculate(network, star_data(remotes=2))


@pytest.fixture(scope="module")
def acm(network):
    return calculate(network, star_data(remotes=2, mode="ACM", symbol_rate=8.0))


class TestOneRemoteEqualsPointToPoint:
    def test_the_same_rows(self, one_remote, pair):
        assert [r.direction for r in one_remote.rows] == [r.direction for r in pair.rows]
        for star_row, p2p_row in zip(one_remote.rows, pair.rows, strict=True):
            assert star_row.modcod == p2p_row.modcod
            assert star_row.hpa_power_w == pytest.approx(p2p_row.hpa_power_w, rel=1e-3)
            assert star_row.allocated_bandwidth_mhz == pytest.approx(p2p_row.allocated_bandwidth_mhz, abs=0.01)
            assert star_row.peb_mhz == pytest.approx(p2p_row.peb_mhz, abs=0.05)
            assert star_row.margin_db == pytest.approx(p2p_row.margin_db, abs=0.05)

    def test_the_same_transponder_totals(self, one_remote, pair):
        star, ref = one_remote.transponder, pair.transponder
        assert star.carriers == ref.carriers == 2
        assert star.used_bandwidth_mhz == pytest.approx(ref.used_bandwidth_mhz, abs=0.01)
        assert star.used_peb_mhz == pytest.approx(ref.used_peb_mhz, abs=0.05)
        assert star.obo_db == pytest.approx(ref.obo_db, abs=0.05)


class TestTheSharedOutbound:
    def test_one_row_per_remote_plus_the_inbound_rows(self, two_remotes):
        assert [r.direction for r in two_remotes.rows] == ["HUB → VSAT-1", "HUB → VSAT-2", "VSAT-1 → HUB", "VSAT-2 → HUB"]
        assert len(two_remotes.links) == len(two_remotes.rows)

    def test_the_outbound_counts_once_in_the_loading(self, two_remotes):
        t = two_remotes.transponder
        outbound = two_remotes.rows[:2]
        inbound = two_remotes.rows[2:]
        assert t.carriers == 3  # one outbound + two SCPC
        assert t.used_bandwidth_mhz == pytest.approx(outbound[0].allocated_bandwidth_mhz + sum(r.allocated_bandwidth_mhz for r in inbound), abs=0.01)
        assert t.used_peb_mhz == pytest.approx(max(r.peb_mhz for r in outbound) + sum(r.peb_mhz for r in inbound), abs=0.05)

    def test_the_hub_buc_covers_the_worst_remote(self, two_remotes):
        hub = next(b for b in two_remotes.buc.stations if b.station == "HUB")
        assert hub.power_w == pytest.approx(max(r.hpa_power_w for r in two_remotes.rows[:2]), rel=1e-3)
        assert hub.carriers == 1  # one physical outbound carrier, sized for the worst remote

    def test_ccm_uses_one_modcod_that_closes_every_remote(self, two_remotes):
        outbound = two_remotes.rows[:2]
        assert len({r.modcod for r in outbound}) == 1
        assert all(r.link_works for r in outbound)
        assert all(r.margin_db >= -0.05 for r in outbound)
        assert two_remotes.network_works


class TestAcm:
    def test_every_remote_gets_a_peak_and_a_guaranteed_modcod(self, acm):
        assert acm.acm is not None
        assert [row.station for row in acm.acm.rows] == ["VSAT-1", "VSAT-2"]
        for row in acm.acm.rows:
            assert row.peak_modcod and row.guaranteed_modcod
            assert row.peak_efficiency_bps_hz >= row.guaranteed_efficiency_bps_hz
            assert row.clear_cni_db > row.availability_cni_db

    def test_the_worse_station_gets_no_better_modcod(self, acm):
        small, large = acm.acm.rows[1], acm.acm.rows[0]  # VSAT-2 has the smaller dish
        assert small.guaranteed_efficiency_bps_hz <= large.guaranteed_efficiency_bps_hz
        assert small.availability_cni_db <= large.availability_cni_db

    def test_the_throughput_is_the_symbol_rate_times_the_average_efficiency(self, acm):
        expected = 8.0 * sum(row.guaranteed_efficiency_bps_hz for row in acm.acm.rows) / 2
        assert acm.acm.throughput_mbps == pytest.approx(expected, abs=0.01)
        assert acm.acm.symbol_rate_msps == pytest.approx(8.0)


class TestValidation:
    def test_the_hub_is_required(self):
        data = star_data()
        del data["hub"]
        with pytest.raises(ValidationError, match="hub"):
            NetworkRequest.model_validate(data)

    def test_the_outbound_must_be_addressed_to_all_remotes(self):
        data = star_data()
        data["links"][0]["destination"] = "VSAT-1"
        with pytest.raises(ValidationError, match="outbound"):
            NetworkRequest.model_validate(data)

    def test_no_remote_to_remote_links(self):
        data = star_data(remotes=2)
        data["links"][1] = {"source": "VSAT-1", "destination": "VSAT-2", "carrier": carrier(1.0)}
        with pytest.raises(ValidationError, match="star"):
            NetworkRequest.model_validate(data)

    def test_fill_transponder_is_not_offered_for_the_star_yet(self):
        with pytest.raises(ValidationError, match="fill_transponder"):
            NetworkRequest.model_validate(star_data(task="fill_transponder"))

    def test_acm_needs_a_symbol_rate_or_an_occupied_bandwidth(self):
        with pytest.raises(ValidationError, match="ACM"):
            NetworkRequest.model_validate(star_data(mode="ACM"))

    def test_the_star_needs_exactly_one_outbound(self):
        data = star_data()
        del data["links"][0]
        with pytest.raises(ValidationError, match="outbound"):
            NetworkRequest.model_validate(data)
