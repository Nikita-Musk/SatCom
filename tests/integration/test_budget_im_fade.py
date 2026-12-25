"""The transponder C/IM in uplink rain: constant (SatMaster) or falling with the fade of the carrier (ETSI TR 102 376-1)."""
import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.session import get_session
from app.main import app


IM_DB = 18.0


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def deep_fade(budget_data):
    budget_data["availability"] = {"overall_pct": 99.98, "uplink_pct": 99.99}  # a fixed split: the program would move it with the margins
    budget_data["satellite"]["transponder"]["c_over_im_db"] = IM_DB
    budget_data["uplink"]["hpa_power_w"] = 100.0  # the power is given: no search that the lowered C/IM could make impossible
    return budget_data


def budget(client, data):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == 200, response.text
    return response.json()


def case(body, name):
    return next(c for c in body["cases"] if c["name"] == name)


def fade_up_db(body):
    return case(body, "Rain Up")["uplink"]["attenuation"]["total_db"] - case(body, "Clear")["uplink"]["attenuation"]["total_db"]


class TestImFallsWithFade:
    def test_by_default_it_is_constant_in_all_cases_as_in_satmaster(self, client, deep_fade):
        body = budget(client, deep_fade)
        assert {c["downlink"]["interference"]["intermodulation_db"] for c in body["cases"]} == {IM_DB}

    def test_when_asked_it_falls_with_the_fade_of_the_carrier_in_uplink_rain(self, client, deep_fade):
        deep_fade["satellite"]["transponder"]["c_over_im_falls_with_fade"] = True
        body = budget(client, deep_fade)
        fade = fade_up_db(body)
        assert fade > 1.0
        assert case(body, "Rain Up")["downlink"]["interference"]["intermodulation_db"] == pytest.approx(IM_DB - fade, abs=0.01)

    def test_clear_sky_and_downlink_rain_are_not_touched(self, client, deep_fade):
        constant = budget(client, deep_fade)
        deep_fade["satellite"]["transponder"]["c_over_im_falls_with_fade"] = True
        falling = budget(client, deep_fade)
        for name in ("Clear", "Rain Dn"):
            assert case(falling, name)["downlink"]["interference"]["intermodulation_db"] == IM_DB
            assert case(falling, name)["end_to_end"]["c_over_ni_db"] == pytest.approx(case(constant, name)["end_to_end"]["c_over_ni_db"], abs=1e-9)

    def test_the_margin_in_uplink_rain_is_lower_and_the_verdict_follows(self, client, deep_fade):
        constant = budget(client, deep_fade)
        deep_fade["satellite"]["transponder"]["c_over_im_falls_with_fade"] = True
        falling = budget(client, deep_fade)
        assert case(falling, "Rain Up")["end_to_end"]["excess_margin_db"] < case(constant, "Rain Up")["end_to_end"]["excess_margin_db"] - 0.2

    def test_the_power_control_takes_part_of_the_fade_off(self, client, deep_fade):
        deep_fade["satellite"]["transponder"]["c_over_im_falls_with_fade"] = True
        deep_fade["uplink"]["power_control_db"] = 3.0
        body = budget(client, deep_fade)
        uncompensated = fade_up_db(body) - 3.0
        assert case(body, "Rain Up")["downlink"]["interference"]["intermodulation_db"] == pytest.approx(IM_DB - uncompensated, abs=0.02)

    def test_a_lone_carrier_has_no_other_carriers_its_c_over_im_is_not_lowered(self, client, deep_fade):
        deep_fade["satellite"]["transponder"].pop("c_over_im_db")
        deep_fade["satellite"]["transponder"].update(carriers=1, c_over_im_falls_with_fade=True)
        body = budget(client, deep_fade)
        rain_up = case(body, "Rain Up")["downlink"]["interference"]["intermodulation_db"]
        assert rain_up is not None and rain_up == case(body, "Clear")["downlink"]["interference"]["intermodulation_db"]

    def test_the_note_about_the_assumption_goes_away_when_the_option_is_on(self, client, deep_fade):
        codes = {n["code"] for n in budget(client, deep_fade)["validity"]}
        assert "transponder.im_uplink_rain" in codes
        deep_fade["satellite"]["transponder"]["c_over_im_falls_with_fade"] = True
        assert "transponder.im_uplink_rain" not in {n["code"] for n in budget(client, deep_fade)["validity"]}
