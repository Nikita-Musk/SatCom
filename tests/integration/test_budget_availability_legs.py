"""The availability of each link given, as SatMaster takes it: the overall one is their product."""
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
def legs(budget_data):
    budget_data["availability"] = {"uplink_pct": 99.95, "downlink_pct": 99.3}
    return budget_data


def post(client, data, expected=200):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == expected, response.text
    return response.json()


class TestLegs:
    def test_the_overall_availability_is_the_product_and_each_link_keeps_its_own(self, client, legs):
        body = post(client, legs)
        assert body["space_segment"]["overall_availability_pct"] == pytest.approx(99.95 * 99.3 / 100, abs=1e-4)
        assert body["derived"]["uplink_availability_pct"] == pytest.approx(99.95, abs=1e-4)
        assert body["derived"]["downlink_availability_pct"] == pytest.approx(99.3, abs=1e-4)

    def test_the_downlink_with_the_overall_gives_the_uplink(self, client, budget_data):
        budget_data["availability"] = {"overall_pct": 99.5, "downlink_pct": 99.6}
        assert post(client, budget_data)["derived"]["uplink_availability_pct"] == pytest.approx(99.5 / 99.6 * 100, abs=1e-4)

    def test_inconsistent_or_incomplete_legs_are_rejected_with_the_reason(self, client, budget_data):
        budget_data["availability"] = {"overall_pct": 99.5, "uplink_pct": 99.9, "downlink_pct": 99.9}
        assert "give two of the three" in post(client, budget_data, 422)["detail"][0]["msg"]
        budget_data["availability"] = {"downlink_pct": 99.9}
        assert "give the uplink one too" in post(client, budget_data, 422)["detail"][0]["msg"]

    def test_a_product_above_the_cap_is_rejected_not_cut(self, client, budget_data):
        # обрезка до 99.99 % сделала бы доли несогласованными, и подбор или анализ отвергли бы запрос на повторной проверке
        budget_data["availability"] = {"uplink_pct": 99.999, "downlink_pct": 99.995}
        assert "above 99.99 %" in post(client, budget_data, 422)["detail"][0]["msg"]

    def test_the_minimal_power_is_found_with_the_legs(self, client, legs):
        body = post(client, legs)  # мощность не задана: подбор (повторная проверка запроса внутри)
        margins = [c["end_to_end"]["excess_margin_db"] for c in body["cases"][1:]]
        assert min(margins) == pytest.approx(0.0, abs=0.02)

    def test_a_sweep_of_the_overall_availability_drops_both_legs(self, client, legs):
        legs["uplink"]["hpa_power_w"] = 40.0
        response = client.post(
            "/api/v1/analysis/sweep",
            json={"request": legs, "parameter": "overall_availability_pct", "start": 99.0, "stop": 99.9, "steps": 3},
        )
        assert response.status_code == 200, response.text
        assert len(response.json()["points"]) == 3

    def test_the_sensitivity_works_with_the_legs(self, client, legs):
        response = client.post("/api/v1/analysis/sensitivity", json=legs)
        assert response.status_code == 200, response.text
