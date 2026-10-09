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


class TestHealth:
    def test_health(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


class TestLinkBudgetEndpoint:
    def test_success(self, client, request_data):
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 200
        body = response.json()
        assert body["performance"]["is_viable"] is True
        assert body["uplink"]["transmit"]["eirp_dbw"] == pytest.approx(71.32, abs=0.01)
        assert body["downlink"]["satellite_eirp_dbw"] == 50.0
        assert body["performance"]["cn_db"] < body["performance"]["cn_downlink_db"]
        assert body["geometry"]["propagation_delay_ms"] == pytest.approx(130.23, abs=0.05)

    def test_invalid_body_returns_422(self, client, request_data):
        request_data["link_params"]["fec_rate"] = "7/8"
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422

    def test_missing_block_returns_422(self, client, request_data):
        del request_data["transmit_side"]
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422

    def test_satellite_below_horizon_returns_422_with_message(self, client, request_data):
        request_data["propagation"]["ground_station"]["longitude_deg"] = -120.0
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422
        assert "below the horizon" in response.json()["detail"]

    def test_low_elevation_returns_422_with_message(self, client, request_data):
        request_data["propagation"]["ground_station"]["latitude_deg"] = 78.0
        request_data["propagation"]["ground_station"]["longitude_deg"] = 51.5
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422
        assert "minimum" in response.json()["detail"]


class TestModCodsEndpoint:
    def test_lists_all_dvbs2_modcods(self, client):
        response = client.get("/api/v1/modcods")
        assert response.status_code == 200
        items = response.json()
        assert len(items) == 28
        qpsk34 = next(i for i in items if i["modulation"] == "QPSK" and i["fec_rate"] == "3/4")
        assert qpsk34["ideal_es_n0_db"] == 4.03


class TestModemsEndpoints:
    def test_empty_catalog(self, client):
        assert client.get("/api/v1/modems").json() == []

    def test_list_and_modcods(self, client, db_session, synthetic_modem):
        saved = SqlAlchemyModemRepository(db_session).save(synthetic_modem)
        modems = client.get("/api/v1/modems").json()
        assert modems[0]["name"] == "Test Modem"
        assert modems[0]["modcod_count"] == 2
        assert modems[0]["max_symbol_rate_msps"] == 40.0

        modcods = client.get(f"/api/v1/modems/{saved.id}/modcods").json()
        assert {(m["modulation"], m["fec_rate"]) for m in modcods} == {("QPSK", "3/4"), ("8PSK", "2/3")}
        assert modcods[0]["ideal_es_n0_db"] == 6.0

    def test_unknown_modem_is_404(self, client):
        assert client.get("/api/v1/modems/999/modcods").status_code == 404


class TestLinkBudgetWithModem:
    def test_uses_modem_threshold_instead_of_standard(self, client, db_session, synthetic_modem, request_data):
        standard = client.post("/api/v1/link-budget", json=request_data).json()["performance"]
        modem_id = SqlAlchemyModemRepository(db_session).save(synthetic_modem).id
        request_data["link_params"]["modem_id"] = modem_id
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 200
        with_modem = response.json()["performance"]
        # modem needs Es/N0 = 6.0 dB (standard: 4.03) → higher required Eb/N0, smaller margin
        assert with_modem["required_eb_n0_db"] > standard["required_eb_n0_db"]
        assert with_modem["link_margin_db"] < standard["link_margin_db"]

    def test_modcod_not_supported_by_modem(self, client, db_session, synthetic_modem, request_data):
        request_data["link_params"]["modem_id"] = SqlAlchemyModemRepository(db_session).save(synthetic_modem).id
        request_data["link_params"]["modulation"] = "32APSK"
        request_data["link_params"]["fec_rate"] = "9/10"
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422
        assert "Test Modem" in response.json()["detail"]

    def test_symbol_rate_outside_modem_range(self, client, db_session, synthetic_modem, request_data):
        request_data["link_params"]["modem_id"] = SqlAlchemyModemRepository(db_session).save(synthetic_modem).id
        request_data["link_params"]["bandwidth_hz"] = 60_000_000  # 50 Msym/s > 40 Msym/s
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422
        assert "outside the range" in response.json()["detail"]

    def test_unknown_modem_id(self, client, request_data):
        request_data["link_params"]["modem_id"] = 12345
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422
        assert "not found" in response.json()["detail"]


class TestPhase4Features:
    def test_amplifier_backoff_reduces_eirp(self, client, request_data):
        plain = client.post("/api/v1/link-budget", json=request_data).json()["uplink"]
        request_data["transmit_side"]["amplifier"] = {"type": "TWTA"}
        body = client.post("/api/v1/link-budget", json=request_data).json()["uplink"]
        amp = body["transmit"]["amplifier"]
        assert amp["type"] == "TWTA"
        assert amp["saturated_power_dbw"] == 20.0
        assert amp["ibo_db"] == 1.0  # QPSK 3/4
        assert amp["obo_db"] == 0.5
        assert amp["output_power_dbw"] == 19.5
        assert body["transmit"]["eirp_dbw"] == pytest.approx(plain["transmit"]["eirp_dbw"] - 0.5, abs=0.01)
        assert plain["transmit"]["amplifier"] is None

    def test_manual_ibo(self, client, request_data):
        request_data["transmit_side"]["amplifier"] = {"type": "SSPA", "ibo_db": 3.0}
        amp = client.post("/api/v1/link-budget", json=request_data).json()["uplink"]["transmit"]["amplifier"]
        assert (amp["type"], amp["ibo_db"], amp["obo_db"]) == ("SSPA", 3.0, 2.5)

    def test_pointing_and_polarization_losses_are_reported_and_applied(self, client, request_data):
        base = client.post("/api/v1/link-budget", json=request_data).json()
        request_data["transmit_side"]["pointing_error_deg"] = 0.1
        request_data["receive_side"]["polarization_error_deg"] = 5.0
        body = client.post("/api/v1/link-budget", json=request_data).json()
        assert body["uplink"]["losses"]["pointing_db"] == pytest.approx(0.731, abs=0.001)
        assert body["downlink"]["losses"]["polarization_db"] == pytest.approx(0.033, abs=0.001)
        assert body["uplink"]["cn_db"] == pytest.approx(base["uplink"]["cn_db"] - 0.731, abs=0.02)
        assert base["uplink"]["losses"] == {"pointing_db": 0.0, "polarization_db": 0.0}

    def test_pointing_error_outside_main_lobe_is_422(self, client, request_data):
        request_data["transmit_side"]["pointing_error_deg"] = 1.0
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422
        assert "Pointing error" in response.json()["detail"]

    def test_interference_contributions(self, client, request_data):
        base = client.post("/api/v1/link-budget", json=request_data).json()["performance"]
        request_data["interference"] = [
            {"name": "Соседний спутник (uplink)", "c_over_i_db": 28.0},
            {"name": "Интермодуляция", "c_over_i_db": 22.0},
        ]
        perf = client.post("/api/v1/link-budget", json=request_data).json()["performance"]
        names = [c["name"] for c in perf["contributions"]]
        assert names == ["Uplink", "Downlink", "Соседний спутник (uplink)", "Интермодуляция"]
        assert perf["cn_db"] < base["cn_db"]
        assert perf["link_margin_db"] < base["link_margin_db"]
        assert [c["name"] for c in base["contributions"]] == ["Uplink", "Downlink"]

    def test_invalid_interference_entry_rejected(self, client, request_data):
        request_data["interference"] = [{"name": "", "c_over_i_db": 20.0}]
        assert client.post("/api/v1/link-budget", json=request_data).status_code == 422


class TestInterferenceBandwidthAndPatterns:
    def post(self, client, request_data):
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 200, response.text
        return response.json()["performance"]

    def contribution(self, perf, name):
        return next(c for c in perf["contributions"] if c["name"] == name)

    def test_interferer_bandwidth_and_offset_change_the_effect(self, client, request_data):
        request_data["interference"] = [{"name": "X", "c_over_i_db": 20.0}]
        full = self.contribution(self.post(client, request_data), "X")
        assert (full["cn_db"], full["overlap_pct"]) == (20.0, 100.0)

        request_data["interference"] = [{"name": "X", "c_over_i_db": 20.0, "bandwidth_mhz": 72}]
        wide = self.contribution(self.post(client, request_data), "X")
        assert wide["overlap_pct"] == 50.0 and wide["cn_db"] == pytest.approx(23.01, abs=0.01)

        request_data["interference"] = [
            {"name": "X", "c_over_i_db": 20.0, "bandwidth_mhz": 36, "center_offset_mhz": 18}
        ]
        shifted = self.contribution(self.post(client, request_data), "X")
        assert shifted["overlap_pct"] == 50.0

    def test_interferer_outside_the_carrier_band_adds_nothing(self, client, request_data):
        base = self.post(client, request_data)["cn_db"]
        request_data["interference"] = [
            {"name": "Far", "c_over_i_db": 3.0, "bandwidth_mhz": 10, "center_offset_mhz": 200}
        ]
        perf = self.post(client, request_data)
        far = self.contribution(perf, "Far")
        assert far["cn_db"] is None and far["overlap_pct"] == 0.0
        assert perf["cn_db"] == base

    def test_adjacent_satellite_from_antenna_pattern(self, client, request_data):
        request_data["adjacent_satellites"] = [{"longitude_deg": 53.5, "eirp_dbw": 50.0}]
        perf = self.post(client, request_data)
        asi = self.contribution(perf, "Соседний спутник 53.5°")
        # D/λ=72, θ=2.16°: G = 29 − 25·log10(2.16) = 20.66 dBi vs main 45.22 dBi → ≈ 24.6 dB
        assert asi["cn_db"] == pytest.approx(24.57, abs=0.05)
        assert "2.16°" in asi["note"] and "S.580-6" in asi["note"]
        assert perf["cn_db"] < 15.0

    def test_pattern_choice_changes_the_result(self, client, request_data):
        request_data["adjacent_satellites"] = [{"name": "ASI", "longitude_deg": 53.5, "eirp_dbw": 50.0}]
        s580 = self.contribution(self.post(client, request_data), "ASI")["cn_db"]
        request_data["antenna_pattern"] = "ITU-R S.465-6"
        s465 = self.contribution(self.post(client, request_data), "ASI")["cn_db"]
        assert s580 - s465 == pytest.approx(3.0, abs=0.02)

    def test_unknown_pattern_is_rejected(self, client, request_data):
        request_data["antenna_pattern"] = "something else"
        assert client.post("/api/v1/link-budget", json=request_data).status_code == 422

    def test_adjacent_satellite_below_horizon_is_422(self, client, request_data):
        request_data["adjacent_satellites"] = [{"longitude_deg": -150.0, "eirp_dbw": 50.0}]
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422
        assert "below the horizon" in response.json()["detail"]

    def test_frequency_reuse_adds_cross_polar_terms_from_rain_depolarization(self, client, request_data):
        request_data["frequency_reuse"] = {"station_xpd_db": 30, "satellite_xpd_db": 30}
        perf = self.post(client, request_data)
        down = self.contribution(perf, "Кросс-поляризация (Downlink)")
        up = self.contribution(perf, "Кросс-поляризация (Uplink)")
        assert down["cn_db"] == pytest.approx(23.8, abs=0.3)
        assert up["cn_db"] < 26.99  # дождь на 14 ГГц добавляет деполяризацию
        assert "дождь" in down["note"]


class TestScenarioEndpoints:
    def create(self, client, request_data, name="Москва Ku", description=""):
        return client.post(
            "/api/v1/scenarios", json={"name": name, "description": description, "request": request_data}
        )

    def test_create_and_get_roundtrip(self, client, request_data):
        response = self.create(client, request_data, description="шлюз")
        assert response.status_code == 201
        created = response.json()
        assert created["name"] == "Москва Ku" and created["description"] == "шлюз"
        fetched = client.get(f"/api/v1/scenarios/{created['id']}").json()
        assert fetched["request"]["transmit_side"]["tx_power_w"] == 100.0
        assert fetched["request"]["link_params"]["modulation"] == "QPSK"
        assert fetched["request"]["propagation"]["ground_station"]["latitude_deg"] == 55.75

    def test_a_saved_scenario_can_be_calculated_again(self, client, request_data):
        saved = self.create(client, request_data).json()
        direct = client.post("/api/v1/link-budget", json=request_data).json()
        again = client.post("/api/v1/link-budget", json=saved["request"]).json()
        assert again == direct

    def test_defaults_are_filled_in_when_saving(self, client, request_data):
        saved = self.create(client, request_data).json()
        assert saved["request"]["interference"] == []
        assert saved["request"]["antenna_pattern"] == "ITU-R S.580-6"

    def test_list(self, client, request_data):
        self.create(client, request_data, "A")
        self.create(client, request_data, "B")
        names = [s["name"] for s in client.get("/api/v1/scenarios").json()]
        assert sorted(names) == ["A", "B"]
        assert "request" not in client.get("/api/v1/scenarios").json()[0]

    def test_duplicate_name_is_409(self, client, request_data):
        self.create(client, request_data, "A")
        response = self.create(client, request_data, "A")
        assert response.status_code == 409
        assert "already exists" in response.json()["detail"]

    def test_invalid_request_body_is_not_saved(self, client, request_data):
        del request_data["satellite"]
        assert self.create(client, request_data).status_code == 422
        assert client.get("/api/v1/scenarios").json() == []

    def test_empty_name_is_422(self, client, request_data):
        assert self.create(client, request_data, name="").status_code == 422

    def test_update(self, client, request_data):
        saved = self.create(client, request_data, "A").json()
        request_data["transmit_side"]["tx_power_w"] = 200.0
        response = client.put(
            f"/api/v1/scenarios/{saved['id']}", json={"name": "A2", "description": "x", "request": request_data}
        )
        assert response.status_code == 200
        assert response.json()["name"] == "A2"
        assert response.json()["request"]["transmit_side"]["tx_power_w"] == 200.0

    def test_update_missing_is_404(self, client, request_data):
        response = client.put("/api/v1/scenarios/999", json={"name": "A", "request": request_data})
        assert response.status_code == 404

    def test_update_to_a_taken_name_is_409(self, client, request_data):
        self.create(client, request_data, "A")
        b = self.create(client, request_data, "B").json()
        response = client.put(f"/api/v1/scenarios/{b['id']}", json={"name": "A", "request": request_data})
        assert response.status_code == 409

    def test_delete(self, client, request_data):
        saved = self.create(client, request_data).json()
        assert client.delete(f"/api/v1/scenarios/{saved['id']}").status_code == 204
        assert client.get(f"/api/v1/scenarios/{saved['id']}").status_code == 404
        assert client.delete(f"/api/v1/scenarios/{saved['id']}").status_code == 404

    def test_get_missing_is_404(self, client):
        assert client.get("/api/v1/scenarios/999").status_code == 404
