import pytest

from app.api.dependencies import get_use_case
from app.application.analysis import PARAMETERS, LinkAnalysis, _with_value
from app.schemas.link_budget import LinkBudgetRequest
from app.infrastructure.db.repository import SqlAlchemyModemRepository


@pytest.fixture
def analysis():
    return LinkAnalysis(get_use_case())


@pytest.fixture
def request_model(request_data):
    return LinkBudgetRequest(**request_data)


class TestWithValue:
    def test_replaces_a_nested_field_and_keeps_the_original(self, request_model):
        changed = _with_value(request_model, "transmit_side.antenna_diameter_m", 5.0)
        assert changed.transmit_side.antenna_diameter_m == 5.0
        assert request_model.transmit_side.antenna_diameter_m == 3.7

    def test_validation_applies(self, request_model):
        with pytest.raises(ValueError):
            _with_value(request_model, "transmit_side.antenna_diameter_m", -1.0)


class TestSweep:
    def test_margin_grows_with_antenna_diameter(self, analysis, request_model):
        result = analysis.sweep(request_model, "rx_antenna_diameter_m", 0.9, 3.0, 8)
        margins = [p.link_margin_db for p in result.points]
        assert len(margins) == 8 and None not in margins
        assert margins == sorted(margins)
        assert result.points[0].value == pytest.approx(0.9)
        assert result.points[-1].value == pytest.approx(3.0)

    def test_doubling_the_rx_dish_adds_about_6db_to_the_downlink(self, analysis, request_model):
        points = analysis.sweep(request_model, "rx_antenna_diameter_m", 1.0, 2.0, 2).points
        assert points[1].cn_downlink_db - points[0].cn_downlink_db == pytest.approx(6.02, abs=0.3)
        assert points[1].cn_uplink_db == points[0].cn_uplink_db  # uplink не зависит от приёмной антенны

    def test_margin_falls_with_availability(self, analysis, request_model):
        margins = [p.link_margin_db for p in analysis.sweep(request_model, "availability_pct", 99.0, 99.99, 5).points]
        assert margins == sorted(margins, reverse=True)

    def test_bandwidth_is_converted_from_mhz(self, analysis, request_model):
        points = analysis.sweep(request_model, "bandwidth_mhz", 18, 36, 2).points
        assert points[0].bit_rate_mbps == pytest.approx(22.312, abs=0.001)
        assert points[1].bit_rate_mbps == pytest.approx(44.624, abs=0.001)

    def test_uncomputable_points_carry_an_error_instead_of_failing(self, analysis, request_model):
        points = analysis.sweep(request_model, "rx_antenna_diameter_m", -1.0, 1.0, 3).points
        assert points[0].error and points[0].link_margin_db is None
        assert points[2].error is None and points[2].link_margin_db is not None

    def test_reports_current_value_and_unit(self, analysis, request_model):
        info = analysis.sweep(request_model, "tx_power_w", 10, 100, 2).parameter
        assert (info.key, info.unit, info.current_value) == ("tx_power_w", "Вт", 100.0)

    def test_unknown_parameter(self, analysis, request_model):
        with pytest.raises(ValueError, match="Unknown parameter"):
            analysis.sweep(request_model, "nope", 0, 1, 2)

    def test_every_listed_parameter_can_be_swept(self, analysis, request_model):
        for key in PARAMETERS:
            current = analysis.parameter_info(PARAMETERS[key], request_model).current_value
            points = analysis.sweep(request_model, key, current * 0.99, current, 2).points
            assert all(p.error is None for p in points), key


class TestModCodTable:
    def test_lists_all_dvbs2_modcods(self, analysis, request_model):
        table = analysis.modcod_table(request_model)
        assert len(table.rows) == 28
        assert all(r.error is None for r in table.rows)

    def test_robust_modcods_have_more_margin(self, analysis, request_model):
        rows = {(r.modulation, r.fec_rate): r for r in analysis.modcod_table(request_model).rows}
        assert rows[("QPSK", "1/4")].link_margin_db > rows[("QPSK", "9/10")].link_margin_db
        assert rows[("QPSK", "9/10")].link_margin_db > rows[("32APSK", "9/10")].link_margin_db

    def test_best_is_the_fastest_working_modcod(self, analysis, request_model):
        table = analysis.modcod_table(request_model)
        best = table.rows[table.best_index]
        assert best.is_viable
        assert all(r.bit_rate_mbps <= best.bit_rate_mbps for r in table.rows if r.is_viable)

    def test_higher_target_margin_picks_a_slower_modcod(self, analysis, request_model):
        relaxed = analysis.modcod_table(request_model, 0.0)
        strict = analysis.modcod_table(request_model, 6.0)
        assert strict.rows[strict.best_index].bit_rate_mbps < relaxed.rows[relaxed.best_index].bit_rate_mbps
        assert sum(r.is_viable for r in strict.rows) < sum(r.is_viable for r in relaxed.rows)

    def test_no_working_modcod(self, analysis, request_model):
        request_model.satellite.eirp_dbw = -10.0
        table = analysis.modcod_table(request_model)
        assert table.best_index is None and not any(r.is_viable for r in table.rows)

    def test_amplifier_backoff_follows_the_modcod(self, analysis, request_model):
        from app.schemas.link_budget import AmplifierParams

        request_model.transmit_side.amplifier = AmplifierParams(type="TWTA")
        rows = {(r.modulation, r.fec_rate): r for r in analysis.modcod_table(request_model).rows}
        # 32APSK требует большего back-off, чем QPSK → меньше мощности → ниже запас на uplink
        plain = LinkAnalysis(get_use_case()).modcod_table(LinkBudgetRequest(**{**request_model.model_dump(mode="json"), "transmit_side": {**request_model.model_dump(mode="json")["transmit_side"], "amplifier": None}}))
        plain_rows = {(r.modulation, r.fec_rate): r for r in plain.rows}
        assert rows[("32APSK", "9/10")].link_margin_db < plain_rows[("32APSK", "9/10")].link_margin_db
        assert rows[("QPSK", "1/4")].link_margin_db == pytest.approx(plain_rows[("QPSK", "1/4")].link_margin_db, abs=0.001)

    def test_modem_catalog_limits_the_rows(self, db_session, synthetic_modem, request_model):
        from app.application.calculate_link_budget import CalculateLinkBudget
        from app.domain.propagation import ItuPropagationModel
        from app.domain.waveform import Dvbs2Catalog

        repo = SqlAlchemyModemRepository(db_session)
        modem_id = repo.save(synthetic_modem).id
        request_model.link_params.modem_id = modem_id
        analysis = LinkAnalysis(CalculateLinkBudget(ItuPropagationModel(), Dvbs2Catalog(), repo))
        table = analysis.modcod_table(request_model)
        assert [(r.modulation, r.fec_rate) for r in table.rows] == [("QPSK", "3/4"), ("8PSK", "2/3")]


class TestSolve:
    def test_finds_the_dish_size_for_a_target_margin(self, analysis, request_model):
        result = analysis.solve(request_model, "rx_antenna_diameter_m", 3.0, 0.3, 4.0)
        assert result.status == "solved"
        assert result.link_margin_db == pytest.approx(3.0, abs=1e-5)
        # проверка независимым расчётом
        check = _with_value(request_model, "receive_side.antenna_diameter_m", result.value)
        assert get_use_case().execute(check).performance.link_margin_db == pytest.approx(3.0, abs=0.02)

    def test_a_larger_target_needs_a_larger_dish(self, analysis, request_model):
        small = analysis.solve(request_model, "rx_antenna_diameter_m", 1.0, 0.3, 6.0).value
        large = analysis.solve(request_model, "rx_antenna_diameter_m", 5.0, 0.3, 6.0).value
        assert large > small

    def test_decreasing_relationship_availability(self, analysis, request_model):
        result = analysis.solve(request_model, "availability_pct", 3.0, 95.0, 99.999)
        assert result.status == "solved"
        assert 95.0 < result.value < 99.999
        assert result.link_margin_db == pytest.approx(3.0, abs=1e-5)

    def test_solution_is_precise_not_limited_by_response_rounding(self, analysis, request_model):
        result = analysis.solve(request_model, "rx_antenna_diameter_m", 3.0, 0.3, 4.0)
        assert result.link_margin_db == pytest.approx(3.0, abs=1e-5)

    def test_target_outside_the_range(self, analysis, request_model):
        result = analysis.solve(request_model, "rx_antenna_diameter_m", 60.0, 0.5, 1.0)
        assert result.status == "not_bracketed"
        assert result.value is None
        assert result.margin_at_low_db < result.margin_at_high_db < 60.0

    def test_invalid_range(self, analysis, request_model):
        assert analysis.solve(request_model, "tx_power_w", 3.0, 100.0, 10.0).status == "error"

    def test_unevaluable_endpoint_is_reported(self, analysis, request_model):
        result = analysis.solve(request_model, "rx_antenna_diameter_m", 3.0, -1.0, 4.0)
        assert result.status == "error" and result.message


class TestAnalysisApi:
    @pytest.fixture
    def client(self, db_session):
        from fastapi.testclient import TestClient

        from app.infrastructure.db.session import get_session
        from app.main import app

        app.dependency_overrides[get_session] = lambda: db_session
        yield TestClient(app)
        app.dependency_overrides.clear()

    def test_parameters(self, client):
        items = client.get("/api/v1/analysis/parameters").json()
        assert {i["key"] for i in items} == set(PARAMETERS)

    def test_sweep(self, client, request_data):
        body = {"request": request_data, "parameter": "tx_power_w", "start": 10, "stop": 200, "steps": 5}
        result = client.post("/api/v1/analysis/sweep", json=body).json()
        assert len(result["points"]) == 5
        assert result["points"][0]["link_margin_db"] < result["points"][-1]["link_margin_db"]
        assert result["parameter"]["current_value"] == 100.0

    def test_sweep_validation(self, client, request_data):
        bad_steps = {"request": request_data, "parameter": "tx_power_w", "start": 1, "stop": 2, "steps": 1}
        assert client.post("/api/v1/analysis/sweep", json=bad_steps).status_code == 422
        unknown = {"request": request_data, "parameter": "nope", "start": 1, "stop": 2, "steps": 3}
        response = client.post("/api/v1/analysis/sweep", json=unknown)
        assert response.status_code == 422 and "Unknown parameter" in response.json()["detail"]

    def test_modcods(self, client, request_data):
        table = client.post("/api/v1/analysis/modcods", json={"request": request_data}).json()
        assert len(table["rows"]) == 28
        assert table["best_index"] is not None

    def test_solve(self, client, request_data):
        body = {"request": request_data, "parameter": "rx_antenna_diameter_m", "target_margin_db": 3, "low": 0.3, "high": 4}
        result = client.post("/api/v1/analysis/solve", json=body).json()
        assert result["status"] == "solved"
        assert result["link_margin_db"] == pytest.approx(3.0, abs=0.01)

    def test_parameters_report_current_values(self, client, request_data):
        items = {i["key"]: i for i in client.post("/api/v1/analysis/parameters", json=request_data).json()}
        assert items["tx_power_w"]["current_value"] == 100.0
        assert items["bandwidth_mhz"]["current_value"] == 36.0
        assert items["rx_antenna_diameter_m"]["current_value"] == 1.8
        assert items["availability_pct"]["current_value"] == 99.9
