"""The demodulator threshold: from the chosen ModCod (standard or modem) or typed by the user (Es/N0 or Eb/N0)."""
import copy
import math

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.repository import SqlAlchemyModemRepository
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


ETA = 1.487473  # QPSK 3/4 (ETSI EN 302 307-1, Table 13)


class TestThresholdOfTheModCod:
    def test_the_standard_gives_both_values(self, client, budget_data):
        d = post(client, budget_data)["derived"]
        assert d["required_es_n0_db"] == 4.03
        assert d["required_eb_n0_db"] == pytest.approx(4.03 - 10 * math.log10(ETA), abs=0.005)  # 2.31 дБ

    def test_a_modem_gives_its_own_threshold(self, client, db_session, synthetic_modem, budget_data):
        budget_data["carrier"]["modem_id"] = SqlAlchemyModemRepository(db_session).save(synthetic_modem).id
        d = post(client, budget_data)["derived"]
        assert d["required_es_n0_db"] == pytest.approx(6.0)
        # у модема своя спектральная эффективность: Eb/N0 пересчитывается по ней
        assert d["required_eb_n0_db"] == pytest.approx(6.0 - 10 * math.log10(d["spectral_efficiency"]), abs=0.01)


class TestThresholdTypedByTheUser:
    def test_a_typed_es_n0_replaces_the_one_of_the_modcod(self, client, budget_data):
        budget_data["carrier"]["required_es_n0_db"] = 5.0
        d = post(client, budget_data)["derived"]
        assert d["required_es_n0_db"] == 5.0
        assert d["required_eb_n0_db"] == pytest.approx(5.0 - 10 * math.log10(ETA), abs=0.005)

    def test_a_typed_eb_n0_gives_es_n0_through_the_spectral_efficiency(self, client, budget_data):
        budget_data["carrier"]["required_eb_n0_db"] = 3.0
        d = post(client, budget_data)["derived"]
        assert d["required_eb_n0_db"] == pytest.approx(3.0, abs=0.005)
        assert d["required_es_n0_db"] == pytest.approx(3.0 + 10 * math.log10(ETA), abs=0.005)  # 4.72 дБ

    def test_the_same_threshold_typed_either_way_gives_the_same_budget(self, client, budget_data):
        es = 3.0 + 10 * math.log10(ETA)
        by_es = copy.deepcopy(budget_data)
        by_es["carrier"]["required_es_n0_db"] = es
        by_eb = copy.deepcopy(budget_data)
        by_eb["carrier"]["required_eb_n0_db"] = 3.0
        assert post(client, by_es)["station_power"]["hpa_power_w"] == pytest.approx(
            post(client, by_eb)["station_power"]["hpa_power_w"], rel=1e-9
        )

    def test_a_higher_threshold_needs_more_power_decibel_for_decibel(self, client, budget_data):
        low = post(client, copy.deepcopy(budget_data))
        budget_data["carrier"]["required_es_n0_db"] = 4.03 + 1.0
        high = post(client, budget_data)
        gain = 10 * math.log10(high["station_power"]["hpa_power_w"] / low["station_power"]["hpa_power_w"])
        assert 0.8 < gain < 1.3  # линия ограничена по downlink: почти 1:1

    def test_the_threshold_does_not_change_the_rate_or_the_band(self, client, budget_data):
        plain = post(client, copy.deepcopy(budget_data))["space_segment"]
        budget_data["carrier"]["required_es_n0_db"] = 9.0
        typed = post(client, budget_data)["space_segment"]
        for key in ("symbol_rate_msps", "occupied_bandwidth_mhz", "allocated_bandwidth_mhz", "information_rate_mbps"):
            assert typed[key] == plain[key], key

    def test_a_typed_threshold_wins_over_the_modem(self, client, db_session, synthetic_modem, budget_data):
        budget_data["carrier"]["modem_id"] = SqlAlchemyModemRepository(db_session).save(synthetic_modem).id
        budget_data["carrier"]["required_es_n0_db"] = 7.5
        assert post(client, budget_data)["derived"]["required_es_n0_db"] == 7.5

    def test_the_implementation_loss_is_added_to_the_typed_threshold_separately(self, client, budget_data):
        # введённый порог оборудования уже может включать потери демодулятора: тогда implementation loss оставляют нулевым
        budget_data["carrier"].update(required_es_n0_db=5.0, implementation_loss_db=0.5)
        body = post(client, budget_data)
        assert body["derived"]["required_es_n0_db"] == 5.0
        total = body["cases"][1]["end_to_end"]
        assert total["implementation_loss_db"] == 0.5 and total["required_es_over_nio_db"] == 5.0

    def test_both_at_once_are_rejected(self, client, budget_data):
        budget_data["carrier"] |= {"required_es_n0_db": 5.0, "required_eb_n0_db": 3.0}
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "not both" in response.text

    @pytest.mark.parametrize("key", ["required_es_n0_db", "required_eb_n0_db"])
    def test_absurd_values_are_rejected(self, client, budget_data, key):
        budget_data["carrier"][key] = 80.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_it_survives_a_scenario_roundtrip(self, client, budget_data):
        budget_data["carrier"]["required_eb_n0_db"] = 3.2
        saved = client.post("/api/v1/scenarios", json={"name": "threshold", "request": budget_data}).json()
        assert saved["request"]["carrier"]["required_eb_n0_db"] == 3.2

    def test_the_solver_keeps_the_typed_threshold(self, client, budget_data):
        budget_data["carrier"]["required_es_n0_db"] = 5.0
        budget_data["uplink"]["hpa_power_w"] = 60.0
        budget_data["solve_for"] = "uplink_antenna_diameter"
        body = post(client, budget_data)
        assert body["derived"]["required_es_n0_db"] == 5.0 and body["solution"]["status"] == "solved"


class TestModCodComparisonIgnoresTheTypedThreshold:
    def test_every_row_has_the_threshold_of_its_own_modcod(self, client, budget_data):
        budget_data["carrier"]["required_es_n0_db"] = 15.0
        response = client.post("/api/v1/analysis/modcods", json={"request": budget_data, "target_margin_db": 0.0})
        assert response.status_code == 200, response.text
        rows = {(r["modulation"], r["fec_rate"]): r for r in response.json()["rows"]}
        assert rows[("QPSK", "3/4")]["required_es_over_no_db"] == pytest.approx(4.03)
        assert rows[("8PSK", "3/4")]["required_es_over_no_db"] == pytest.approx(7.91)


class TestStationTypeDefault:
    def assumptions(self, body):
        return {a["key"]: a["value"] for a in body["assumptions"]}

    @pytest.mark.parametrize(("kind", "loss"), [("VSAT", 0.3), ("HUB", 1.0), ("DEFAULT", 0.5)])
    def test_the_coupling_loss_follows_the_type(self, client, budget_data, kind, loss):
        for leg in ("uplink", "downlink"):
            budget_data[leg]["site"].pop("coupling_loss_db")
            budget_data[leg]["site"]["station_type"] = kind
        found = self.assumptions(post(client, budget_data))
        assert found["uplink.coupling_loss_db"] == loss and found["downlink.coupling_loss_db"] == loss

    def test_a_typed_coupling_loss_still_wins(self, client, budget_data):
        budget_data["uplink"]["site"]["station_type"] = "DEFAULT"
        budget_data["uplink"]["site"]["coupling_loss_db"] = 0.8
        assert "uplink.coupling_loss_db" not in self.assumptions(post(client, budget_data))

    def test_an_unknown_type_is_rejected(self, client, budget_data):
        budget_data["uplink"]["site"]["station_type"] = "GATEWAY"
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422
