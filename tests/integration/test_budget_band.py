"""The band (C, Ku) follows the frequency of each station and picks the typical values; a band given in the request must agree with the frequencies."""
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


def assumptions(body):
    return {a["key"]: a for a in body["assumptions"]}


def typical(data):
    """The station values are left to the program (AUTO): the band decides them."""
    for leg in ("uplink", "downlink"):
        site = data[leg]["site"]
        for key in ("antenna_efficiency", "coupling_loss_db", "mispoint_loss_db"):
            site.pop(key, None)
    data["uplink"].pop("interference", None)
    data["downlink"].pop("interference", None)
    data["downlink"].pop("lnb_noise_figure_db", None)
    data["downlink"].pop("antenna_noise_temperature_k", None)
    return data


@pytest.fixture
def ku(budget_data):
    return typical(copy.deepcopy(budget_data))


@pytest.fixture
def c_band(budget_data):
    data = typical(copy.deepcopy(budget_data))
    data["uplink"]["site"]["frequency_ghz"] = 6.2
    data["downlink"]["site"]["frequency_ghz"] = 3.8
    return data


class TestChosenBand:
    def test_the_chosen_band_gives_the_same_result_as_the_band_of_the_frequency(self, client, ku):
        by_frequency = post(client, copy.deepcopy(ku))
        ku["band"] = "Ku"
        chosen = post(client, ku)
        assert chosen["station_power"] == by_frequency["station_power"]
        assert chosen["cases"][0]["end_to_end"] == by_frequency["cases"][0]["end_to_end"]

    def test_c_band_values_for_c_band(self, client, c_band):
        c_band["band"] = "C"
        found = assumptions(post(client, c_band))
        assert found["downlink.lnb_noise_figure_db"]["value"] == 0.5
        assert found["uplink.interference.co_channel"]["value"] == 96.0

    def test_ku_band_values_for_ku_band(self, client, ku):
        ku["band"] = "Ku"
        found = assumptions(post(client, ku))
        assert found["downlink.lnb_noise_figure_db"]["value"] == 1.0
        assert found["uplink.interference.co_channel"]["value"] == 106.0

    def test_the_antenna_values_follow_the_band(self, client, ku, c_band):
        ku["band"], c_band["band"] = "Ku", "C"
        mispoint_ku = assumptions(post(client, ku))["uplink.mispoint_loss_db"]["value"]
        mispoint_c = assumptions(post(client, c_band))["uplink.mispoint_loss_db"]["value"]
        assert mispoint_c < mispoint_ku / 3  # методика: у C-диапазона потери на наведение намного меньше

    def test_the_report_names_the_band(self, client, ku, c_band):
        assert post(client, copy.deepcopy(ku))["derived"]["band"] == "Ku"
        c_band["band"] = "C"
        assert post(client, c_band)["derived"]["band"] == "C"


class TestAutomaticBand:
    def test_without_the_choice_the_band_follows_the_frequency_and_is_recorded(self, client, ku, c_band):
        note = assumptions(post(client, ku))["band"]
        assert note["value"].startswith("Ku") and note["source"] == "computed"
        assert assumptions(post(client, c_band))["band"]["value"].startswith("C")

    def test_the_two_legs_may_be_in_different_bands_each_gets_the_values_of_its_own(self, client, ku):
        ku["uplink"]["site"]["frequency_ghz"] = 6.2  # C-band uplink, Ku-band downlink
        body = post(client, ku)
        found = assumptions(body)
        assert found["band"]["value"] == "C / Ku (по частоте)" and body["derived"]["band"] == "C / Ku"
        assert found["downlink.lnb_noise_figure_db"]["value"] == 1.0  # the downlink is Ku
        assert found["uplink.interference.co_channel"]["value"] == 96.0  # the uplink is C

    def test_a_frequency_between_the_bands_does_not_stop_the_calculation(self, client, ku):
        ku["uplink"]["site"]["frequency_ghz"] = 9.0
        body = post(client, ku)
        assert "band" in assumptions(body)  # the downlink still names its band
        assert any(n["code"] == "uplink.frequency" for n in body["validity"])  # outside the checked ranges: said in the notes

    def test_a_chosen_band_is_not_an_automatic_choice(self, client, ku):
        ku["band"] = "Ku"
        assert "band" not in assumptions(post(client, ku))


class TestBandAndFrequencyMustAgree:
    def test_ku_frequencies_in_c_band_are_rejected(self, client, ku):
        ku["band"] = "C"
        response = client.post("/api/v1/budget", json=ku)
        assert response.status_code == 422
        assert "outside the C-band" in response.json()["detail"] and "14.2" in response.json()["detail"]

    def test_c_frequencies_in_ku_band_are_rejected(self, client, c_band):
        c_band["band"] = "Ku"
        response = client.post("/api/v1/budget", json=c_band)
        assert response.status_code == 422 and "outside the Ku-band" in response.json()["detail"]

    def test_the_downlink_frequency_is_checked_too(self, client, ku):
        ku["band"] = "Ku"
        ku["downlink"]["site"]["frequency_ghz"] = 3.8
        response = client.post("/api/v1/budget", json=ku)
        assert response.status_code == 422 and "downlink" in response.json()["detail"]

    def test_only_c_and_ku_can_be_chosen(self, client, ku):
        ku["band"] = "Ka"
        assert client.post("/api/v1/budget", json=ku).status_code == 422

    def test_it_survives_a_scenario_roundtrip(self, client, ku):
        ku["band"] = "Ku"
        saved = client.post("/api/v1/scenarios", json={"name": "band", "request": ku}).json()
        assert saved["request"]["band"] == "Ku"
