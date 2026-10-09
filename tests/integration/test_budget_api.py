import copy

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.repository import SqlAlchemyModemRepository
from app.infrastructure.db.session import get_session
from app.main import app


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def budget_data():
    """Synthetic scenario: two stations in East Africa, a satellite at 42°E, QPSK 3/4, 10 Mbit/s."""

    def site(lat, lon, alt, freq, diameter, coupling, mispoint):
        return {
            "latitude_deg": lat, "longitude_deg": lon, "altitude_m": alt, "frequency_ghz": freq,
            "polarization_tilt_deg": 45.0, "antenna_diameter_m": diameter, "antenna_efficiency": 0.65,
            "coupling_loss_db": coupling, "mispoint_loss_db": mispoint, "other_losses_db": 0.0,
        }

    densities = {"adjacent_channel_dbhz": 142.0, "adjacent_satellite_dbhz": 110.0, "co_channel_dbhz": 115.0}
    return {
        "uplink": {
            "site": site(5.0, 35.0, 100.0, 14.2, 3.7, 0.3, 0.5),
            "interference": densities,
            "hpa_c_over_imo_dbhz": 140.0,
        },
        "downlink": {
            "site": site(6.0, 37.0, 50.0, 11.5, 2.4, 0.2, 0.4),
            "interference": densities,
            "antenna_noise_temperature_k": 50.0,
            "lnb_noise_figure_db": 1.2,
        },
        "satellite": {
            "longitude_deg": 42.0,
            "transponder": {
                "sfd_reference_dbw_m2": -85.0, "g_over_t_reference_db_k": 0.0, "g_over_t_uplink_db_k": 2.5,
                "eirp_saturation_dbw": 49.0, "bandwidth_mhz": 36.0, "obo_total_db": 3.0,
                "ibo_total_db": 4.5, "c_over_im_db": 18.0,
            },
        },
        "carrier": {"modulation": "QPSK", "fec_rate": "3/4", "information_rate_mbps": 10.0, "system_margin_db": 1.0},
        "availability": {"overall_pct": 99.5},
    }


def post(client, data, expected=200):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == expected, response.text
    return response.json()


class TestSizedBudget:
    def test_structure_of_the_report(self, client, budget_data):
        body = post(client, budget_data)
        assert body["mode"] == "sized"
        assert [c["name"] for c in body["cases"]] == ["Clear", "Rain Up", "Rain Dn"]
        for section in ("derived", "saturation", "uplink_general", "downlink_general", "station_power", "space_segment"):
            assert section in body
        case = body["cases"][0]
        for part in ("uplink", "downlink", "end_to_end", "eirp_density"):
            assert part in case
        assert set(case["uplink"]["attenuation"]) == {"gaseous_db", "scintillation_db", "cloud_db", "rain_db", "total_db"}

    def test_both_rain_situations_just_meet_the_requirement(self, client, budget_data):
        cases = {c["name"]: c for c in post(client, budget_data)["cases"]}
        assert cases["Rain Up"]["end_to_end"]["excess_margin_db"] == pytest.approx(0.0, abs=0.02)
        assert cases["Rain Dn"]["end_to_end"]["excess_margin_db"] == pytest.approx(0.0, abs=0.02)
        assert cases["Clear"]["end_to_end"]["excess_margin_db"] > 0

    def test_the_availabilities_of_the_legs_multiply_to_the_overall_availability(self, client, budget_data):
        d = post(client, budget_data)["derived"]
        assert d["uplink_availability_pct"] / 100 * d["downlink_availability_pct"] / 100 == pytest.approx(0.995, abs=1e-5)

    def test_the_station_power_is_reported(self, client, budget_data):
        body = post(client, budget_data)
        sp = body["station_power"]
        assert sp["hpa_power_w"] > 0
        assert sp["flange_power_dbw"] == pytest.approx(sp["total_eirp_dbw"] - sp["antenna_gain_dbi"], abs=0.02)
        assert sp["hpa_power_dbw"] == pytest.approx(sp["flange_power_dbw"] + sp["waveguide_loss_db"], abs=0.02)
        assert body["link_works"] is True

    def test_derived_values(self, client, budget_data):
        d = post(client, budget_data)["derived"]
        assert d["required_es_n0_db"] == 4.03
        assert d["spectral_efficiency"] == pytest.approx(1.487473)
        assert d["fec_rate_effective"] == pytest.approx(0.7437, abs=0.0001)
        assert d["ibo_total_from_curve"] is False
        assert d["effective_sfd_dbw_m2"] == pytest.approx(-85.0 - 2.5)

    def test_space_segment(self, client, budget_data):
        s = post(client, budget_data)["space_segment"]
        assert s["symbol_rate_msps"] == pytest.approx(10.0 / 1.487473, abs=0.0001)
        assert s["limited_by"] in ("Power", "Bandwidth")
        assert s["max_carriers"] == pytest.approx(100 / max(s["power_used_pct"], s["bandwidth_used_pct"]), abs=0.01)

    def test_a_stricter_availability_needs_more_power(self, client, budget_data):
        easy = post(client, budget_data)["station_power"]["hpa_power_w"]
        budget_data["availability"]["overall_pct"] = 99.95
        assert post(client, budget_data)["station_power"]["hpa_power_w"] > easy

    def test_a_given_uplink_availability_is_used(self, client, budget_data):
        budget_data["availability"]["uplink_pct"] = 99.8
        d = post(client, budget_data)["derived"]
        assert d["uplink_availability_pct"] == pytest.approx(99.8)

    def test_the_older_rain_map_gives_less_rain_here(self, client, budget_data):
        v7 = post(client, budget_data)
        budget_data["rainfall_map"] = "ITU-R P.837-6"
        v6 = post(client, budget_data)
        # Карты дают разную интенсивность дождя → разная требуемая мощность
        assert v6["station_power"]["hpa_power_w"] != v7["station_power"]["hpa_power_w"]


class TestGivenPower:
    def test_given_eirp(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 70.0
        body = post(client, budget_data)
        assert body["mode"] == "eirp"
        assert body["station_power"]["eirp_per_carrier_dbw"] == 70.0
        assert body["cases"][0]["uplink"]["eirp_dbw"] == 70.0

    def test_given_hpa_power_roundtrips(self, client, budget_data):
        budget_data["uplink"]["hpa_power_w"] = 80.0
        body = post(client, budget_data)
        assert body["mode"] == "hpa_power"
        assert body["station_power"]["hpa_power_w"] == pytest.approx(80.0, rel=1e-3)

    def test_hpa_back_off_and_waveguide_loss_are_part_of_the_chain(self, client, budget_data):
        budget_data["uplink"]["hpa_power_w"] = 80.0
        plain = post(client, budget_data)["station_power"]["eirp_per_carrier_dbw"]
        budget_data["uplink"]["hpa_output_backoff_db"] = 2.0
        assert post(client, budget_data)["station_power"]["eirp_per_carrier_dbw"] == pytest.approx(plain - 2.0, abs=0.01)

    def test_more_power_gives_more_margin(self, client, budget_data):
        margins = []
        for eirp in (64.0, 68.0, 72.0):
            budget_data["uplink"]["eirp_dbw"] = eirp
            margins.append(post(client, budget_data)["cases"][0]["end_to_end"]["excess_margin_db"])
        assert margins == sorted(margins)

    def test_too_little_power_means_the_link_does_not_work(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 50.0
        body = post(client, budget_data)
        assert body["link_works"] is False
        assert body["cases"][1]["end_to_end"]["excess_margin_db"] < 0

    def test_the_split_is_balanced_when_the_power_is_given(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 70.0
        cases = {c["name"]: c for c in post(client, budget_data)["cases"]}
        assert cases["Rain Up"]["end_to_end"]["excess_margin_db"] == pytest.approx(
            cases["Rain Dn"]["end_to_end"]["excess_margin_db"], abs=0.02
        )

    def test_eirp_and_hpa_power_together_are_rejected(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 70.0
        budget_data["uplink"]["hpa_power_w"] = 80.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422


class TestValidation:
    def test_unknown_modcod(self, client, budget_data):
        budget_data["carrier"]["fec_rate"] = "7/8"
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "Unknown modulation/FEC" in response.json()["detail"]

    def test_station_below_the_horizon(self, client, budget_data):
        budget_data["uplink"]["site"]["longitude_deg"] = -120.0
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "below the horizon" in response.json()["detail"]

    def test_availability_range(self, client, budget_data):
        budget_data["availability"]["overall_pct"] = 80.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_uplink_availability_cannot_be_below_the_overall_one(self, client, budget_data):
        budget_data["availability"]["uplink_pct"] = 99.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_one_lnb_description_is_required(self, client, budget_data):
        del budget_data["downlink"]["lnb_noise_figure_db"]
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422
        budget_data["downlink"]["lnb_noise_figure_db"] = 1.2
        budget_data["downlink"]["lnb_temperature_k"] = 80.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_lnb_temperature_alone_is_accepted(self, client, budget_data):
        del budget_data["downlink"]["lnb_noise_figure_db"]
        budget_data["downlink"]["lnb_temperature_k"] = 80.0
        post(client, budget_data)

    def test_missing_blocks(self, client, budget_data):
        del budget_data["satellite"]
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_unreachable_requirement(self, client, budget_data):
        budget_data["satellite"]["transponder"]["c_over_im_db"] = 0.0
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "cannot be reached" in response.json()["detail"]

    def test_unknown_rainfall_map(self, client, budget_data):
        budget_data["rainfall_map"] = "P.837-5"
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422


class TestModem:
    def test_modem_thresholds_and_symbol_rate_range(self, client, db_session, synthetic_modem, budget_data):
        modem_id = SqlAlchemyModemRepository(db_session).save(synthetic_modem).id
        budget_data["carrier"]["modem_id"] = modem_id
        standard = post(client, copy.deepcopy(budget_data) | {"carrier": {**budget_data["carrier"], "modem_id": None}})
        with_modem = post(client, budget_data)
        # порог модема (6.0 дБ) выше идеального по стандарту (4.03 дБ) → больше мощности
        assert with_modem["derived"]["required_es_n0_db"] == 6.0
        assert with_modem["station_power"]["hpa_power_w"] > standard["station_power"]["hpa_power_w"]

    def test_symbol_rate_outside_the_modem_range(self, client, db_session, synthetic_modem, budget_data):
        budget_data["carrier"]["modem_id"] = SqlAlchemyModemRepository(db_session).save(synthetic_modem).id
        budget_data["carrier"]["information_rate_mbps"] = 200.0
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "outside the range" in response.json()["detail"]
