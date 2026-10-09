import pytest
from fastapi.testclient import TestClient

from app.application.budget_analysis import PARAMETERS, BudgetAnalysis, _with_value
from app.api.dependencies import _itu_model
from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.domain.waveform import Dvbs2Catalog
from app.infrastructure.db.session import get_session
from app.main import app
from app.schemas.budget import BudgetRequest


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def analysis():
    return BudgetAnalysis(CalculateCarrierBudget(_itu_model, Dvbs2Catalog()))


@pytest.fixture
def fixed_power(budget_data):
    """Power given (so margins are meaningful instead of being sized to zero)."""
    budget_data["uplink"]["hpa_power_w"] = 40.0
    return BudgetRequest.model_validate(budget_data)


class TestWithValue:
    def test_replaces_a_field_and_keeps_the_original(self, fixed_power):
        changed = _with_value(fixed_power, PARAMETERS["uplink_antenna_diameter_m"], 5.0)
        assert changed.uplink.site.antenna_diameter_m == 5.0
        assert fixed_power.uplink.site.antenna_diameter_m == 3.7

    def test_switching_from_hpa_power_to_eirp_clears_the_alternative(self, fixed_power):
        changed = _with_value(fixed_power, PARAMETERS["uplink_eirp_dbw"], 60.0)
        assert changed.uplink.eirp_dbw == 60.0 and changed.uplink.hpa_power_w is None

    def test_a_rate_in_another_unit_replaces_the_given_one(self, fixed_power):
        changed = _with_value(fixed_power, PARAMETERS["symbol_rate_msps"], 5.0)
        assert changed.carrier.symbol_rate_msps == 5.0 and changed.carrier.information_rate_mbps is None

    def test_an_empty_branch_is_created(self, budget_data):
        budget_data["downlink"].pop("lnb_noise_figure_db")
        request = BudgetRequest.model_validate(budget_data)
        assert _with_value(request, PARAMETERS["lnb_noise_figure_db"], 0.9).downlink.lnb_noise_figure_db == 0.9

    def test_validation_applies(self, fixed_power):
        with pytest.raises(ValueError):
            _with_value(fixed_power, PARAMETERS["uplink_antenna_diameter_m"], -1.0)


class TestSweep:
    def test_margin_grows_with_downlink_antenna(self, analysis, fixed_power):
        result = analysis.sweep(fixed_power, "downlink_antenna_diameter_m", 1.0, 3.0, 4)
        margins = [p.worst_excess_margin_db for p in result.points]
        assert len(margins) == 4 and margins == sorted(margins)
        assert result.mode == "hpa_power"
        assert result.points[0].value == pytest.approx(1.0) and result.points[-1].value == pytest.approx(3.0)

    def test_a_point_equals_the_plain_budget(self, analysis, fixed_power, client, budget_data):
        point = analysis.sweep(fixed_power, "downlink_antenna_diameter_m", 2.4, 2.4, 2).points[0]
        body = client.post("/api/v1/budget", json=budget_data).json()
        assert point.worst_excess_margin_db == pytest.approx(min(c["end_to_end"]["excess_margin_db"] for c in body["cases"]), abs=1e-9)
        assert point.hpa_power_w == body["station_power"]["hpa_power_w"]

    def test_sized_power_grows_with_the_rate(self, analysis, budget_data):
        request = BudgetRequest.model_validate(budget_data)
        points = analysis.sweep(request, "information_rate_mbps", 5.0, 20.0, 3).points
        powers = [p.hpa_power_w for p in points]
        assert powers == sorted(powers) and powers[0] < powers[-1]
        assert all(abs(p.worst_excess_margin_db) < 0.05 for p in points)  # подобрано под нулевой запас

    def test_points_that_cannot_be_calculated_are_reported_not_hidden(self, analysis, fixed_power):
        result = analysis.sweep(fixed_power, "overall_availability_pct", 99.0, 99.999, 2)
        assert len(result.points) == 1
        assert result.failures[0].value == pytest.approx(99.999) and "availability" in result.failures[0].error

    def test_unknown_parameter(self, analysis, fixed_power):
        with pytest.raises(ValueError, match="Unknown parameter"):
            analysis.sweep(fixed_power, "nope", 0, 1, 3)

    def test_needs_two_points(self, analysis, fixed_power):
        with pytest.raises(ValueError):
            analysis.sweep(fixed_power, "uplink_antenna_diameter_m", 1, 2, 1)


class TestParameters:
    def test_current_values_and_auto(self, analysis, budget_data):
        budget_data["downlink"].pop("lnb_noise_figure_db")
        infos = {i.key: i for i in analysis.parameters(BudgetRequest.model_validate(budget_data))}
        assert infos["uplink_antenna_diameter_m"].current_value == 3.7
        assert infos["lnb_noise_figure_db"].current_value is None
        assert infos["hpa_power_w"].current_value is None


class TestModCodTable:
    def test_fixed_power_marks_the_most_efficient_working_modcod(self, analysis, fixed_power):
        table = analysis.modcod_table(fixed_power)
        assert table.mode == "hpa_power" and len(table.rows) > 20
        assert table.best_index is not None
        best = table.rows[table.best_index]
        assert best.is_viable
        assert all(r.spectral_efficiency <= best.spectral_efficiency for r in table.rows if r.is_viable)
        assert all(r.metrics is not None for r in table.rows if r.error is None)

    def test_the_row_of_the_request_matches_the_plain_budget(self, analysis, fixed_power, client, budget_data):
        table = analysis.modcod_table(fixed_power)
        row = next(r for r in table.rows if (r.modulation, r.fec_rate) == ("QPSK", "3/4"))
        body = client.post("/api/v1/budget", json=budget_data).json()
        assert row.metrics.hpa_power_w == body["station_power"]["hpa_power_w"]
        assert row.metrics.worst_excess_margin_db == pytest.approx(min(c["end_to_end"]["excess_margin_db"] for c in body["cases"]), abs=1e-9)

    def test_higher_order_modulations_need_more_power_when_sized(self, analysis, budget_data):
        table = analysis.modcod_table(BudgetRequest.model_validate(budget_data))
        assert table.mode == "sized"
        power = {(r.modulation, r.fec_rate): r.metrics.hpa_power_w for r in table.rows if r.metrics}
        assert power[("16APSK", "3/4")] > power[("QPSK", "3/4")]
        best = table.rows[table.best_index]
        assert best.metrics.hpa_power_w == min(r.metrics.hpa_power_w for r in table.rows if r.is_viable)

    def test_a_stricter_target_removes_working_modcods(self, analysis, fixed_power):
        loose = sum(bool(r.is_viable) for r in analysis.modcod_table(fixed_power, 0.0).rows)
        strict = sum(bool(r.is_viable) for r in analysis.modcod_table(fixed_power, 6.0).rows)
        assert strict < loose


class TestEndpoints:
    def test_parameters(self, client, budget_data):
        keys = {p["key"] for p in client.get("/api/v1/analysis/parameters").json()}
        assert {"uplink_antenna_diameter_m", "hpa_power_w", "information_rate_mbps"} <= keys
        with_values = client.post("/api/v1/analysis/parameters", json=budget_data).json()
        assert next(p for p in with_values if p["key"] == "uplink_antenna_diameter_m")["current_value"] == 3.7

    def test_sweep(self, client, budget_data):
        budget_data["uplink"]["hpa_power_w"] = 40.0
        response = client.post(
            "/api/v1/analysis/sweep",
            json={"request": budget_data, "parameter": "uplink_antenna_diameter_m", "start": 2.0, "stop": 4.0, "steps": 3},
        )
        assert response.status_code == 200, response.text
        assert len(response.json()["points"]) == 3

    def test_unknown_parameter_is_422(self, client, budget_data):
        response = client.post(
            "/api/v1/analysis/sweep", json={"request": budget_data, "parameter": "x", "start": 0, "stop": 1, "steps": 3}
        )
        assert response.status_code == 422

    def test_modcods(self, client, budget_data):
        budget_data["uplink"]["hpa_power_w"] = 40.0
        response = client.post("/api/v1/analysis/modcods", json={"request": budget_data, "target_margin_db": 1.0})
        assert response.status_code == 200, response.text
        assert response.json()["target_margin_db"] == 1.0

    def test_the_old_solve_endpoint_is_gone(self, client, budget_data):
        assert client.post("/api/v1/analysis/solve", json={}).status_code == 404
