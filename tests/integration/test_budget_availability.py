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


class TestGivenAvailabilityIsExact:
    @pytest.mark.parametrize("target", [95.0, 99.0, 99.5, 99.9, 99.95, 99.99])
    def test_the_total_is_exactly_what_was_asked_and_the_legs_multiply_to_it(self, client, budget_data, target):
        budget_data["availability"]["overall_pct"] = target
        body = post(client, budget_data)
        assert body["space_segment"]["overall_availability_pct"] == target
        up, down = body["derived"]["uplink_availability_pct"], body["derived"]["downlink_availability_pct"]
        assert up / 100 * down / 100 * 100 == pytest.approx(target, abs=2e-4)  # округление отчёта до 4 знаков
        assert body.get("solution") is None

    def test_a_given_availability_never_becomes_a_found_one(self, client, budget_data):
        budget_data["availability"]["overall_pct"] = 99.99
        budget_data["uplink"]["hpa_power_w"] = 5.0  # мощность задана — всё равно доступность остаётся ровно 99.99
        body = post(client, budget_data)
        assert body["space_segment"]["overall_availability_pct"] == 99.99 and body["solution"] is None

    def test_a_requirement_the_power_cannot_meet_is_reported_as_a_negative_margin_not_a_changed_target(self, client, budget_data):
        budget_data["availability"]["overall_pct"] = 99.99
        budget_data["uplink"]["hpa_power_w"] = 0.05
        body = post(client, budget_data)
        assert body["space_segment"]["overall_availability_pct"] == 99.99
        assert body["link_works"] is False


class TestAutoAvailability:
    @pytest.fixture
    def auto(self, budget_data):
        budget_data["availability"] = {}
        budget_data["uplink"]["hpa_power_w"] = 5.0  # на этой мощности предел внутри диапазона модели
        return budget_data

    def test_it_finds_the_maximal_availability_for_the_given_power(self, client, auto):
        body = post(client, auto)
        solution = body["solution"]
        assert solution["target"] == "availability" and solution["status"] == "solved"
        assert 95.0 <= solution["value"] <= 99.99
        assert body["space_segment"]["overall_availability_pct"] == pytest.approx(solution["value"], abs=1e-4)
        assert body["link_works"] is True

    def test_the_found_value_is_the_largest_that_still_works(self, client, auto):
        found = post(client, auto)["solution"]["value"]
        assert found < 99.99
        auto["availability"] = {"overall_pct": round(found - 0.001, 4)}
        assert post(client, auto)["link_works"] is True
        auto["availability"] = {"overall_pct": min(99.99, round(found + 0.01, 4))}
        assert post(client, auto)["link_works"] is False

    def test_more_power_allows_a_higher_availability(self, client, auto):
        low = post(client, auto)["solution"]["value"]
        auto["uplink"]["hpa_power_w"] = 400.0
        assert post(client, auto)["solution"]["value"] >= low

    def test_the_limit_of_the_model_is_reported_as_such(self, client, auto):
        auto["uplink"]["hpa_power_w"] = 5000.0
        solution = post(client, auto)["solution"]
        assert solution["value"] == pytest.approx(99.99, abs=1e-6) and solution["status"] == "at_limit"

    def test_it_needs_the_uplink_power(self, client, budget_data):
        budget_data["availability"] = {}
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "AUTO" in response.text

    def test_it_cannot_be_combined_with_another_unknown(self, client, auto):
        auto["solve_for"] = "uplink_antenna_diameter"
        assert client.post("/api/v1/budget", json=auto).status_code == 422

    def test_the_explicit_form_gives_the_same_answer(self, client, auto):
        implicit = post(client, auto)
        auto["availability"] = {"overall_pct": 99.0}
        auto["solve_for"] = "availability"
        assert post(client, auto)["solution"]["value"] == pytest.approx(implicit["solution"]["value"], abs=1e-6)

    def test_it_survives_a_scenario_roundtrip(self, client, auto):
        saved = client.post("/api/v1/scenarios", json={"name": "AUTO availability", "request": auto}).json()
        assert saved["request"]["availability"]["overall_pct"] is None and saved["legacy"] is False
        assert post(client, saved["request"])["solution"]["target"] == "availability"
