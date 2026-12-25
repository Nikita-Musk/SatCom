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

    @pytest.fixture
    def balanced(self, automatic):
        """A link that needs neither the whole power nor leaves much of it spare: the point follows the link (PEB = BW)."""
        automatic["downlink"]["site"]["antenna_diameter_m"] = 1.8
        automatic["carrier"] |= {"modulation": "8PSK", "fec_rate": "3/4"}
        automatic["satellite"]["transponder"]["balanced"] = True
        return automatic

    def test_peb_equal_to_bw_in_the_balanced_mode_is_explained(self, client, balanced):
        body = post(client, balanced)
        assert body["derived"]["transponder_backoff_source"] == "balanced"
        found = notes(body)
        assert "transponder.balanced" in found and "PEB равен BW по построению" in found["transponder.balanced"]["message"]

    def test_the_explanation_is_not_given_when_the_point_is_fixed_or_typed(self, client, balanced):
        balanced["satellite"]["transponder"]["balanced"] = False
        assert "transponder.balanced" not in notes(post(client, balanced))
        balanced["satellite"]["transponder"]["balanced"] = True
        balanced["satellite"]["transponder"]["obo_total_db"] = 3.0
        assert "transponder.balanced" not in notes(post(client, balanced))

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


class TestIntermodulationInUplinkRain:
    """SatMaster keeps the transponder C/IM constant in uplink rain; ETSI TR 102 376-1 lowers it with the fade."""

    @pytest.fixture
    def heavy_rain(self, budget_data):
        budget_data["availability"] = {"overall_pct": 99.98}
        budget_data["satellite"]["transponder"]["c_over_im_db"] = 12.0
        return budget_data

    def test_a_poor_c_over_im_and_a_deep_fade_make_the_constant_assumption_visible(self, client, heavy_rain):
        found = notes(post(client, heavy_rain))
        assert "transponder.im_uplink_rain" in found
        message = found["transponder.im_uplink_rain"]["message"]
        assert "SatMaster" in message and "Rain Up" in message and "ETSI TR 102 376-1" in message

    def test_the_effect_is_a_warning_from_one_db_and_a_note_below(self, client, heavy_rain):
        severities = {}
        for c_over_im in (12.0, 25.0):
            heavy_rain["satellite"]["transponder"]["c_over_im_db"] = c_over_im
            severities[c_over_im] = notes(post(client, heavy_rain)).get("transponder.im_uplink_rain", {}).get("severity")
        assert severities[12.0] == "warning"
        assert severities[25.0] in ("info", None)

    def test_a_clean_transponder_has_nothing_to_say(self, client, heavy_rain):
        heavy_rain["satellite"]["transponder"]["c_over_im_db"] = 60.0
        assert "transponder.im_uplink_rain" not in notes(post(client, heavy_rain))

    def test_a_lone_carrier_has_no_intermodulation_to_question(self, client, heavy_rain):
        heavy_rain["satellite"]["transponder"].pop("c_over_im_db")
        heavy_rain["satellite"]["transponder"]["carriers"] = 1
        assert "transponder.im_uplink_rain" not in notes(post(client, heavy_rain))
