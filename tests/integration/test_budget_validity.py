"""The result tells where it is on solid ground (checked against SatMaster Pro) and where it is an extrapolation."""
import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.session import get_session
from app.main import app


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def post(client, data):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == 200, response.text
    return response.json()


def notes(body):
    return {n["code"]: n for n in body["validity"]}


@pytest.fixture
def automatic(budget_data):
    t = budget_data["satellite"]["transponder"]
    for key in ("ibo_total_db", "obo_total_db", "c_over_im_db"):
        t.pop(key)
    t["carriers"] = 4
    return budget_data


class TestValidityNotes:
    def test_a_fully_given_point_inside_the_checked_ranges_has_nothing_to_warn_about(self, client, budget_data):
        assert post(client, budget_data)["validity"] == []

    def test_the_automatic_amplifier_point_is_said_to_come_from_satmaster(self, client, automatic):
        found = notes(post(client, automatic))
        assert found["transponder.curve"]["severity"] == "info"
        assert "SatMaster" in found["transponder.curve"]["message"] and "IBO, OBO и C/IM" in found["transponder.curve"]["message"]

    def test_a_given_output_back_off_beyond_the_measured_range_is_a_warning(self, client, automatic):
        automatic["satellite"]["transponder"]["obo_total_db"] = 8.0
        found = notes(post(client, automatic))
        assert found["transponder.curve"]["severity"] == "warning" and "за пределами 1–5 дБ" in found["transponder.curve"]["message"]

    def test_the_intermodulation_beyond_the_measured_input_back_off_is_a_warning(self, client, automatic):
        automatic["satellite"]["transponder"].update(type="SSPA", obo_total_db=12.0)
        found = notes(post(client, automatic))
        assert "transponder.c_over_im" in found and found["transponder.c_over_im"]["severity"] == "warning"

    def test_a_typed_c_over_im_is_not_questioned(self, client, automatic):
        automatic["satellite"]["transponder"].update(obo_total_db=12.0, c_over_im_db=25.0)
        assert "transponder.c_over_im" not in notes(post(client, automatic))

    def test_a_frequency_outside_c_and_ku_is_a_warning_for_that_leg(self, client, budget_data):
        budget_data["downlink"]["site"]["frequency_ghz"] = 19.7
        budget_data["uplink"]["site"]["frequency_ghz"] = 29.5
        found = notes(post(client, budget_data))
        assert found["uplink.frequency"]["severity"] == "warning" and "29.5" in found["uplink.frequency"]["message"]
        assert "downlink.frequency" in found

    def test_a_low_elevation_is_a_warning(self, client, budget_data):
        budget_data["downlink"]["site"].update(latitude_deg=62.0, longitude_deg=75.0)
        budget_data["uplink"]["site"].update(latitude_deg=62.0, longitude_deg=75.0)
        budget_data["satellite"]["longitude_deg"] = 20.0
        found = notes(post(client, budget_data))
        assert "downlink.elevation" in found and "ниже 10°" in found["downlink.elevation"]["message"]

    def test_the_antenna_noise_is_questioned_only_when_it_is_calculated(self, client, budget_data):
        budget_data["downlink"].pop("antenna_noise_temperature_k")
        budget_data["downlink"]["site"]["antenna_efficiency"] = 0.8
        assert "downlink.antenna_noise" in notes(post(client, budget_data))
        budget_data["downlink"]["antenna_noise_temperature_k"] = 50.0
        assert "downlink.antenna_noise" not in notes(post(client, budget_data))

    def test_the_warnings_come_first(self, client, automatic):
        automatic["satellite"]["transponder"]["obo_total_db"] = 8.0
        automatic["downlink"]["site"]["frequency_ghz"] = 19.7
        severities = [n["severity"] for n in post(client, automatic)["validity"]]
        assert severities == sorted(severities, key=lambda s: s != "warning")
