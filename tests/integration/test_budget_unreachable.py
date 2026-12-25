"""
A requirement that no uplink power reaches is a result, not an error: like SatMaster the program prints what is reachable,
the margin stays negative, `link_works` is false and the validity note says which terms limit the link.
Also the floor of a shared transponder: the fixed point of the methodology, not the single-carrier point of the ModCod.
"""
import pytest
from fastapi.testclient import TestClient

from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.application.calculate_network import CalculateNetwork
from app.domain.propagation import ItuPropagationModel
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog
from app.infrastructure.db.session import get_session
from app.main import app
from app.schemas.network import NetworkRequest


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def budget(client, data):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == 200, response.text
    return response.json()


def worst_margin(body):
    return min(c["end_to_end"]["excess_margin_db"] for c in body["cases"] if c["name"] != "Clear")


def note(body, code):
    return next((n for n in body["validity"] if n["code"] == code), None)


@pytest.fixture
def intermodulation_limited(budget_data):
    """The transponder's C/IM is 0 dB: QPSK 3/4 cannot be received however strong the uplink is."""
    budget_data["satellite"]["transponder"]["c_over_im_db"] = 0.0
    return budget_data


class TestUnreachableRequirement:
    def test_it_is_a_result_with_a_negative_margin_not_an_error(self, client, intermodulation_limited):
        body = budget(client, intermodulation_limited)
        assert body["link_works"] is False
        assert worst_margin(body) < 0
        assert body["station_power"]["hpa_power_w"] > 0

    def test_the_note_says_what_limits_the_link(self, client, intermodulation_limited):
        found = note(budget(client, intermodulation_limited), "link.unreachable")
        assert found is not None and found["severity"] == "warning"
        assert "C/IM" in found["message"] and "не достигается ни при какой мощности" in found["message"]

    def test_the_note_is_listed_first(self, client, intermodulation_limited):
        assert budget(client, intermodulation_limited)["validity"][0]["code"] == "link.unreachable"

    def test_a_link_that_closes_has_no_such_note(self, client, budget_data):
        body = budget(client, budget_data)
        assert body["link_works"] is True and note(body, "link.unreachable") is None

    def test_more_power_only_overdrives_the_transponder(self, client, intermodulation_limited):
        """
        The power in the report is the most the operating point of the transponder takes. 10 dB more drives the
        transponder past it towards saturation: the margin grows by at most the output back-off that was left, and the
        carrier then takes more than the planned power (over 100 %).
        """
        body = budget(client, intermodulation_limited)
        stronger = intermodulation_limited | {
            "uplink": {**intermodulation_limited["uplink"], "eirp_dbw": body["station_power"]["eirp_per_carrier_dbw"] + 10.0}
        }
        overdriven = budget(client, stronger)
        assert worst_margin(overdriven) - worst_margin(body) <= body["derived"]["transponder_obo_db"] + 0.05
        assert overdriven["space_segment"]["power_used_pct"] > 100.0 and overdriven["link_works"] is False

    def test_the_availability_split_is_found_for_the_best_margin(self, client, intermodulation_limited):
        body = budget(client, intermodulation_limited)
        assert 99.5 < body["derived"]["uplink_availability_pct"] <= 100.0
        assert 99.5 < body["derived"]["downlink_availability_pct"] <= 100.0

    def test_a_typed_availability_split_is_kept(self, client, intermodulation_limited):
        intermodulation_limited["availability"]["uplink_pct"] = 99.8
        assert budget(client, intermodulation_limited)["derived"]["uplink_availability_pct"] == pytest.approx(99.8)


class TestSharedTransponderFloor:
    """A shared transponder never goes closer to saturation than the fixed point of the methodology (OBO 3 dB)."""

    @pytest.fixture
    def shared(self, budget_data):
        transponder = budget_data["satellite"]["transponder"]
        for key in ("ibo_total_db", "obo_total_db", "c_over_im_db"):
            transponder.pop(key)
        transponder.update(type="TWTA", carriers=4, balanced=True)
        budget_data["carrier"].update(modulation="16APSK", fec_rate="3/4", information_rate_mbps=4.0)
        budget_data["availability"]["overall_pct"] = 99.0
        return budget_data

    def test_a_heavy_modcod_stops_at_the_methodology_point_not_at_the_one_of_a_lone_carrier(self, client, shared):
        derived = budget(client, shared)["derived"]
        assert derived["transponder_backoff_source"] == "power_limited"
        # TWTA, OBO 3 dB, four carriers: IBO 6.29 dB (EBU's lone-carrier point of 16APSK would be 4 dB)
        assert derived["transponder_ibo_db"] == pytest.approx(6.29, abs=0.02)
        assert derived["transponder_obo_db"] == pytest.approx(3.0, abs=0.02)

    def test_it_needs_no_more_power_than_the_fixed_point_of_satmaster(self, client, shared):
        balanced = budget(client, shared)["station_power"]["hpa_power_w"]
        shared["satellite"]["transponder"]["balanced"] = False
        fixed = budget(client, shared)["station_power"]["hpa_power_w"]
        assert balanced <= fixed * 1.001

    def test_a_lone_carrier_keeps_the_point_of_its_modcod(self, client, budget_data):
        transponder = budget_data["satellite"]["transponder"]
        for key in ("ibo_total_db", "obo_total_db", "c_over_im_db"):
            transponder.pop(key)
        transponder.update(type="TWTA", carriers=1, balanced=True)
        budget_data["carrier"].update(modulation="16APSK", fec_rate="3/4", information_rate_mbps=10.0)
        budget_data["availability"]["overall_pct"] = 99.0
        derived = budget(client, budget_data)["derived"]
        assert derived["transponder_ibo_db"] >= 4.0 - 1e-6  # EBU: 16APSK in a TWTA, IBO 4 dB / OBO 1.6 dB


def network_data(rate_ab, rate_ba, **transponder):
    """A 1.2 m and a 0.9 m station at Ku-band (synthetic); the carriers of the two directions share one transponder."""
    return {
        "topology": "point_to_point",
        "task": "rates_given",
        "satellite": {
            "longitude_deg": 42.0,
            "transponder": {"sfd_reference_dbw_m2": -85.0, "g_over_t_uplink_db_k": 2.5, "eirp_saturation_dbw": 49.0, "bandwidth_mhz": 36.0, **transponder},
        },
        "stations": [
            {"name": "A", "latitude_deg": 5.0, "longitude_deg": 35.0, "antenna_diameter_m": 1.2, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5},
            {"name": "B", "latitude_deg": 6.0, "longitude_deg": 37.0, "antenna_diameter_m": 0.9, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5},
        ],
        "links": [
            {"source": "A", "destination": "B", "carrier": {"standard": "DVB-S2", "information_rate_mbps": rate_ab}},
            {"source": "B", "destination": "A", "carrier": {"standard": "DVB-S2", "information_rate_mbps": rate_ba}},
        ],
        "availability": {"overall_pct": 99.5},
    }


@pytest.fixture(scope="module")
def network():
    return CalculateNetwork(CalculateCarrierBudget(ItuPropagationModel, Dvbs2Catalog(), extended_catalog=Dvbs2xCatalog()))


class TestNetworkSkipsAnUnreachableModCod:
    def test_the_choice_is_made_among_the_modcods_that_can_close(self, network):
        """With the intermodulation limiting every carrier, ModCod AUTO takes a robust one instead of failing."""
        result = network.execute(NetworkRequest.model_validate(network_data(2.0, 1.0, c_over_im_db=11.0)))
        assert all(row.link_works for row in result.rows)
        assert all(row.modcod.split()[0] in ("QPSK", "8PSK") for row in result.rows)

    def test_when_none_can_the_error_names_the_limit(self, network):
        with pytest.raises(ValueError, match=r"No ModCod closes the direction A → B.*cannot be reached with any uplink power"):
            network.execute(NetworkRequest.model_validate(network_data(2.0, 1.0, c_over_im_db=-10.0)))


class TestOverdrivenTransponder:
    """A typed power that drives the transponder past saturation: the output stops at saturation, the note says why."""

    @pytest.fixture
    def overdriven(self, budget_data):
        budget_data["satellite"]["transponder"] |= {"ibo_total_db": 2.5, "obo_total_db": 1.0}
        budget_data["uplink"]["hpa_power_w"] = 2000.0
        return budget_data

    def test_the_satellite_gives_no_more_than_saturation(self, client, overdriven):
        body = budget(client, overdriven)
        saturation = overdriven["satellite"]["transponder"]["eirp_saturation_dbw"]
        clear = body["cases"][0]
        assert clear["uplink"]["ibo_per_carrier_db"] < 0  # вход сильнее насыщения
        assert clear["downlink"]["eirp_per_carrier_dbw"] == pytest.approx(saturation)
        # мощность — вся мощность насыщения: на OBO 1 дБ больше рабочей точки, а не тысячи процентов
        assert body["space_segment"]["power_used_pct"] == pytest.approx(100 * 10 ** 0.1, abs=0.1)
        assert body["link_works"] is False

    def test_the_note_says_how_much_power_would_be_enough(self, client, overdriven):
        message = note(budget(client, overdriven), "transponder.overdriven")["message"]
        assert "больше, чем нужно для его насыщения" in message and "вместо 2000.0 Вт" in message

    def test_no_note_at_the_operating_point(self, client, budget_data):
        assert note(budget(client, budget_data), "transponder.overdriven") is None
