"""
A typed number of carriers without the uplink power and the availability is a loading plan, as in SatMaster: each of the N
equal carriers takes 1/N of the transponder power, the uplink EIRP follows from the operating point, and the availability is
the highest one that power allows.
"""
import math

import pytest
from fastapi.testclient import TestClient

from app.calculations.transmitter import calculate_ibo_from_obo
from app.infrastructure.db.session import get_session
from app.main import app


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def plan(budget_data):
    """OBO 3 dB given, IBO and C/IM from the characteristic, N carriers, no power and no availability."""
    t = budget_data["satellite"]["transponder"]
    for key in ("ibo_total_db", "c_over_im_db"):
        t.pop(key)
    t |= {"type": "LTWTA", "obo_total_db": 3.0, "carriers": 4}
    budget_data["availability"].pop("overall_pct")
    budget_data["uplink"].pop("eirp_dbw", None)
    budget_data["uplink"].pop("hpa_power_w", None)
    return budget_data


def post(client, data, expected=200):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == expected, response.text
    return response.json()


def assumptions(body):
    return {a["key"]: a for a in body["assumptions"]}


class TestLoadingPlan:
    def test_each_carrier_takes_one_over_n_of_the_transponder_power(self, client, plan):
        body = post(client, plan)
        assert body["space_segment"]["power_used_pct"] == pytest.approx(25.0, abs=0.01)
        ibo = calculate_ibo_from_obo(3.0, "LTWTA", 4)
        clear = body["cases"][0]["uplink"]
        assert clear["ibo_total_db"] == pytest.approx(ibo, abs=0.01)
        assert clear["ibo_per_carrier_db"] == pytest.approx(ibo + 10 * math.log10(4), abs=0.01)

    def test_the_power_follows_the_plan_not_the_margin(self, client, plan):
        body = post(client, plan)
        notes = assumptions(body)
        assert "4 равных несущих" in notes["transponder.load_plan"]["value"]
        assert notes["uplink.eirp_dbw"]["source"] == "computed"
        assert body["mode"] == "eirp" and body["solution"]["target"] == "availability"
        # мощность на HPA — из EIRP плана
        assert body["station_power"]["eirp_per_carrier_dbw"] == pytest.approx(notes["uplink.eirp_dbw"]["value"], abs=0.01)

    def test_more_carriers_less_power_per_carrier(self, client, plan):
        powers = []
        for n in (1, 2, 4, 8):
            plan["satellite"]["transponder"]["carriers"] = n
            body = post(client, plan)
            powers.append(body["station_power"]["hpa_power_w"])
            assert body["space_segment"]["power_used_pct"] == pytest.approx(100.0 / n, abs=0.01)
        assert powers == sorted(powers, reverse=True)

    def test_the_availability_is_the_highest_the_power_allows(self, client, plan):
        plan["satellite"]["transponder"]["carriers"] = 8  # 12.5 % мощности на несущую: доступность ограничена
        body = post(client, plan)
        found = body["solution"]
        assert found["target"] == "availability" and found["status"] == "solved" and 99.0 < found["value"] < 99.99
        assert min(c["end_to_end"]["excess_margin_db"] for c in body["cases"][1:]) == pytest.approx(0.0, abs=0.05)
        # больше мощности на несущую (меньше несущих) — доступность выше
        plan["satellite"]["transponder"]["carriers"] = 4
        assert post(client, plan)["solution"]["value"] > found["value"]

    def test_a_given_availability_keeps_the_sizing_by_the_margin(self, client, plan):
        plan["availability"] = {"overall_pct": 99.5}
        body = post(client, plan)
        assert body["mode"] == "sized"
        assert "transponder.load_plan" not in assumptions(body)

    def test_a_given_power_is_never_replaced(self, client, plan):
        plan["uplink"]["hpa_power_w"] = 80.0
        body = post(client, plan)
        assert body["mode"] == "hpa_power" and "transponder.load_plan" not in assumptions(body)

    def test_without_the_number_of_carriers_the_unknown_availability_still_needs_a_power(self, client, plan):
        plan["satellite"]["transponder"].pop("carriers")
        assert client.post("/api/v1/budget", json=plan).status_code == 422

    def test_without_a_back_off_the_fixed_point_of_the_methodology_is_the_plan(self, client, plan):
        plan["satellite"]["transponder"].pop("obo_total_db")
        body = post(client, plan)
        assert body["derived"]["transponder_obo_db"] == 3.0 and body["derived"]["transponder_backoff_source"] == "typical"
