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
