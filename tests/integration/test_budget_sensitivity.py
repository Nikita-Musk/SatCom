"""How far the result can move because of the values the program chose itself."""
import math

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.session import get_session
from app.main import app


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def minimal():
    return {
        "uplink": {"site": {"latitude_deg": 5.0, "longitude_deg": 35.0, "frequency_ghz": 14.2, "antenna_diameter_m": 3.7}},
        "downlink": {"site": {"latitude_deg": 6.0, "longitude_deg": 37.0, "frequency_ghz": 11.5, "antenna_diameter_m": 2.4}},
        "satellite": {
            "longitude_deg": 42.0,
            "transponder": {"sfd_reference_dbw_m2": -85.0, "g_over_t_uplink_db_k": 2.5, "eirp_saturation_dbw": 49.0, "bandwidth_mhz": 36.0},
        },
        "carrier": {"standard": "DVB-S2", "modulation": "QPSK", "fec_rate": "3/4", "information_rate_mbps": 10.0},
        "availability": {"overall_pct": 99.5},
    }


def analyse(client, data, expected=200):
    response = client.post("/api/v1/analysis/sensitivity", json=data)
    assert response.status_code == expected, response.text
    return response.json()


def by_key(body):
    return {i["key"]: i for i in body["items"]}


class TestSensitivity:
    def test_the_base_is_the_sized_power_with_a_zero_margin(self, client, minimal):
        body = analyse(client, minimal)
        budget = client.post("/api/v1/budget", json=minimal).json()
        assert body["hpa_power_w"] == pytest.approx(budget["station_power"]["hpa_power_w"], rel=1e-6)
        assert body["worst_margin_db"] == pytest.approx(0.0, abs=0.05)
        assert 0.5 < body["margin_per_power_db"] <= 1.02

    def test_only_the_values_the_program_chose_are_varied_largest_first(self, client, minimal):
        body = analyse(client, minimal)
        effects = [i["power_equivalent_db"] for i in body["items"]]
        assert effects == sorted(effects, reverse=True) and len(effects) >= 8
        assert {"downlink.coupling_loss_db", "uplink.mispoint_loss_db", "transponder.c_over_im_db", "downlink.antenna_noise_temperature_k"} <= by_key(body).keys()

    def test_a_value_typed_by_the_user_is_not_varied(self, client, minimal):
        minimal["downlink"]["antenna_noise_temperature_k"] = 60.0
        minimal["downlink"]["site"]["coupling_loss_db"] = 0.4
        keys = by_key(analyse(client, minimal)).keys()
        assert "downlink.antenna_noise_temperature_k" not in keys and "downlink.coupling_loss_db" not in keys
        assert "uplink.coupling_loss_db" in keys

    def test_the_system_margin_is_a_choice_not_an_uncertainty(self, client, minimal):
        assert "carrier.system_margin_db" not in by_key(analyse(client, minimal))

    def test_the_directions_are_physical(self, client, minimal):
        items = by_key(analyse(client, minimal))
        # больше потерь и шума — запас меньше; больше КПД и помеха слабее — запас больше
        assert items["downlink.coupling_loss_db"]["margin_change_plus_db"] < 0 < items["downlink.coupling_loss_db"]["margin_change_minus_db"]
        assert items["downlink.antenna_noise_temperature_k"]["margin_change_plus_db"] < 0
        assert items["uplink.antenna_efficiency"]["margin_change_plus_db"] > 0 > items["uplink.antenna_efficiency"]["margin_change_minus_db"]
        assert items["transponder.c_over_im_db"]["margin_change_plus_db"] > 0

    def test_the_spread_is_the_root_sum_of_squares(self, client, minimal):
        body = analyse(client, minimal)
        assert body["spread_db"] == pytest.approx(math.sqrt(sum(i["power_equivalent_db"] ** 2 for i in body["items"])), abs=0.01)

    def test_a_given_power_keeps_the_power_and_reads_the_margin(self, client, minimal):
        minimal["uplink"]["hpa_power_w"] = 20.0
        body = analyse(client, minimal)
        assert body["hpa_power_w"] == 20.0 and body["worst_margin_db"] > 3.0

    def test_other_tasks_are_refused(self, client, minimal):
        minimal["solve_for"] = "information_rate"
        minimal["uplink"]["hpa_power_w"] = 20.0
        minimal["carrier"]["information_rate_mbps"] = None
        assert "plain budget" in analyse(client, minimal, expected=422)["detail"]
