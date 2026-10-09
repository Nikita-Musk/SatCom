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
