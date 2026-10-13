"""A carrier must fit into the transponder: its bandwidth and its power may not exceed what the transponder has."""
import copy

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.session import get_session
from app.main import app


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def post(client, data, expected=200):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == expected, response.text
    return response.json()


@pytest.fixture
def automatic(budget_data):
    for key in ("ibo_total_db", "obo_total_db", "c_over_im_db"):
        budget_data["satellite"]["transponder"].pop(key)
    return budget_data


class TestBandwidth:
    def test_a_carrier_wider_than_the_transponder_is_impossible(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 60.0  # QPSK 3/4: ≈ 48 МГц выделено в транспондере 36 МГц
        body = post(client, automatic)
        ss = body["space_segment"]
        assert ss["bandwidth_used_pct"] > 100.0
        assert ss["fits_transponder"] is False and body["link_works"] is False

    def test_the_link_has_a_margin_but_it_does_not_help(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 60.0
        body = post(client, automatic)
        for case in body["cases"]:
            if case["name"] != "Clear":
                assert case["end_to_end"]["excess_margin_db"] >= -0.02  # мощности хватает, не хватает полосы
        assert body["link_works"] is False

    def test_a_carrier_that_fits_works(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 30.0
        body = post(client, automatic)
        assert body["space_segment"]["bandwidth_used_pct"] < 100.0
        assert body["space_segment"]["fits_transponder"] is True and body["link_works"] is True

    def test_a_given_power_does_not_change_it(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 60.0
        automatic["uplink"]["hpa_power_w"] = 500.0
        assert post(client, automatic)["link_works"] is False

    def test_the_maximal_rate_never_exceeds_the_transponder(self, client, automatic):
        automatic["solve_for"] = "information_rate"
        automatic["carrier"]["information_rate_mbps"] = None
        automatic["uplink"]["eirp_dbw"] = 70.0
        body = post(client, automatic)
        assert body["space_segment"]["bandwidth_used_pct"] <= 100.01
        assert body["space_segment"]["occupied_bandwidth_mhz"] <= 36.0 + 0.01


class TestPower:
    """With a fixed operating point the carrier cannot take more than the share of the power that is left to it."""

    def test_more_uplink_power_than_the_operating_point_allows_over_drives_the_transponder(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 72.0  # предел при IBO 4.5 дБ — около 70.7 дБВт
        body = post(client, budget_data)
        ss = body["space_segment"]
        assert ss["power_used_pct"] > 100.0
        # PEB больше полосы транспондера — энергетики транспондера не хватает
        assert ss["power_equivalent_bandwidth_mhz"] > 36.0
        assert ss["fits_transponder"] is False and body["link_works"] is False

    def test_a_lower_power_is_fine(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 66.0
        body = post(client, budget_data)
        assert body["space_segment"]["power_used_pct"] < 100.0
        assert body["space_segment"]["fits_transponder"] is True and body["link_works"] is True

    def test_the_boundary_is_the_whole_power(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 70.0
        assert post(client, budget_data)["space_segment"]["fits_transponder"] is True
        budget_data["uplink"]["eirp_dbw"] = 71.0
        assert post(client, budget_data)["space_segment"]["fits_transponder"] is False


class TestLoneCarrier:
    """A carrier alone in the transponder has all its power: the operating point follows the carrier."""

    def test_the_equivalent_bandwidth_is_the_whole_transponder(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 1
        ss = post(client, automatic)["space_segment"]
        assert ss["power_used_pct"] == pytest.approx(100.0, abs=0.01)
        assert ss["power_equivalent_bandwidth_mhz"] == pytest.approx(36.0, abs=0.01)

    def test_the_operating_point_follows_the_uplink_power(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 1
        points = {}
        for eirp in (60.0, 66.0):
            automatic["uplink"]["eirp_dbw"] = eirp
            d = post(client, automatic)["derived"]
            points[eirp] = d["transponder_ibo_db"]
            assert d["transponder_backoff_source"] == "balanced"
        assert points[60.0] - points[66.0] == pytest.approx(6.0, abs=0.01)  # на 6 дБ больше EIRP — на 6 дБ ближе к насыщению

    def test_the_link_is_closed_by_the_operating_point_not_by_a_fixed_one(self, client, automatic):
        # Один и тот же результат при подборе мощности и при заданной найденной мощности
        automatic["satellite"]["transponder"]["carriers"] = 1
        sized = post(client, automatic)
        checked = copy.deepcopy(automatic)
        checked["uplink"]["hpa_power_w"] = sized["station_power"]["hpa_power_w"]
        again = post(client, checked)
        assert again["derived"]["transponder_ibo_db"] == pytest.approx(sized["derived"]["transponder_ibo_db"], abs=0.02)
        assert min(c["end_to_end"]["excess_margin_db"] for c in again["cases"][1:]) == pytest.approx(0.0, abs=0.03)

    def test_it_is_not_driven_closer_to_saturation_than_the_modcod_allows(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 1
        automatic["carrier"] |= {"modulation": "16APSK", "fec_rate": "3/4"}
        automatic["uplink"]["eirp_dbw"] = 74.0  # IBO несущей около 1 дБ, а 16APSK требует не меньше 4 дБ
        body = post(client, automatic)
        assert body["derived"]["transponder_ibo_db"] == pytest.approx(4.0)
        assert body["space_segment"]["power_used_pct"] > 100.0 and body["link_works"] is False

    def test_a_link_that_needs_more_power_than_the_transponder_has_is_impossible(self, client, automatic):
        # слабая приёмная антенна: чтобы закрыть downlink, нужно больше мощности, чем способен дать транспондер
        automatic["satellite"]["transponder"]["carriers"] = 1
        automatic["downlink"]["site"]["antenna_diameter_m"] = 0.6
        automatic["carrier"] |= {"modulation": "16APSK", "fec_rate": "3/4", "information_rate_mbps": 40.0}
        body = post(client, automatic)
        assert body["space_segment"]["power_used_pct"] > 100.0 and body["link_works"] is False
