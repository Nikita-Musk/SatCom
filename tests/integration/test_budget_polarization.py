"""Linear polarization: the wave is rotated at the station by the skew, and the rain model uses that tilt."""
import pytest
from fastapi.testclient import TestClient

from app.calculations.geometry import polarization_skew_deg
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


def assumptions(body):
    return {a["key"]: a for a in body["assumptions"]}


@pytest.fixture
def data(budget_data):
    budget_data["uplink"]["eirp_dbw"] = 70.0  # мощность задана: меняется только погода
    budget_data["uplink"].pop("hpa_power_w", None)
    return budget_data


def with_polarization(data, polarization=None, tilt=None):
    for leg in ("uplink", "downlink"):
        data[leg]["site"].pop("polarization", None)
        data[leg]["site"].pop("polarization_tilt_deg", None)
        if polarization:
            data[leg]["site"]["polarization"] = polarization
        if tilt is not None:
            data[leg]["site"]["polarization_tilt_deg"] = tilt
    return data


class TestPolarization:
    def test_the_tilt_of_a_vertical_wave_is_ninety_degrees_minus_the_skew(self, client, data):
        body = post(client, with_polarization(data, "vertical"))
        site = data["downlink"]["site"]
        skew = polarization_skew_deg(site["latitude_deg"], site["longitude_deg"], data["satellite"]["longitude_deg"])
        tilt = assumptions(body)["downlink.polarization_tilt_deg"]
        assert tilt["value"] == pytest.approx(90.0 - skew, abs=0.01) and tilt["source"] == "computed"

    def test_the_tilt_of_a_horizontal_wave_is_the_skew(self, client, data):
        body = post(client, with_polarization(data, "horizontal"))
        site = data["uplink"]["site"]
        skew = polarization_skew_deg(site["latitude_deg"], site["longitude_deg"], data["satellite"]["longitude_deg"])
        assert assumptions(body)["uplink.polarization_tilt_deg"]["value"] == pytest.approx(skew, abs=0.01)

    def test_circular_is_forty_five_degrees(self, client, data):
        body = post(client, with_polarization(data, "circular"))
        assert assumptions(body)["downlink.polarization_tilt_deg"]["value"] == 45.0

    def test_a_given_tilt_replaces_the_named_polarization(self, client, data):
        body = post(client, with_polarization(data, "vertical", tilt=30.0))
        assert "downlink.polarization_tilt_deg" not in assumptions(body)

    def test_horizontal_rain_is_heavier_than_vertical_in_ku(self, client, data):
        # станция севернее, где скос мал и «горизонтальная» остаётся близка к горизонтальной
        data["downlink"]["site"].update(latitude_deg=50.0, longitude_deg=30.0)
        horizontal = post(client, with_polarization(data, "horizontal"))["cases"][2]["downlink"]["attenuation"]["rain_db"]
        vertical = post(client, with_polarization(data, "vertical"))["cases"][2]["downlink"]["attenuation"]["rain_db"]
        assert horizontal > vertical

    def test_without_a_polarization_the_circular_assumption_stays(self, client, data):
        body = post(client, with_polarization(data))
        assert assumptions(body)["downlink.polarization_tilt_deg"]["value"] == 45.0
