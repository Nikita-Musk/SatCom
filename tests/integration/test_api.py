import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


class TestHealth:
    def test_health(self):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


class TestLinkBudgetEndpoint:
    def test_success(self, request_data):
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 200
        body = response.json()
        assert body["performance"]["is_viable"] is True
        assert body["uplink"]["transmit"]["eirp_dbw"] == pytest.approx(71.32, abs=0.01)
        assert body["downlink"]["satellite_eirp_dbw"] == 50.0
        assert body["performance"]["cn_db"] < body["performance"]["cn_downlink_db"]
        assert body["geometry"]["propagation_delay_ms"] == pytest.approx(130.23, abs=0.05)

    def test_invalid_body_returns_422(self, request_data):
        request_data["link_params"]["fec_rate"] = "7/8"
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422

    def test_missing_block_returns_422(self, request_data):
        del request_data["transmit_side"]
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422

    def test_satellite_below_horizon_returns_422_with_message(self, request_data):
        request_data["propagation"]["ground_station"]["longitude_deg"] = -120.0
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422
        assert "below the horizon" in response.json()["detail"]

    def test_low_elevation_returns_422_with_message(self, request_data):
        request_data["propagation"]["ground_station"]["latitude_deg"] = 78.0
        request_data["propagation"]["ground_station"]["longitude_deg"] = 51.5
        response = client.post("/api/v1/link-budget", json=request_data)
        assert response.status_code == 422
        assert "minimum" in response.json()["detail"]


class TestModCodsEndpoint:
    def test_lists_all_dvbs2_modcods(self):
        response = client.get("/api/v1/modcods")
        assert response.status_code == 200
        items = response.json()
        assert len(items) == 28
        qpsk34 = next(i for i in items if i["modulation"] == "QPSK" and i["fec_rate"] == "3/4")
        assert qpsk34["ideal_es_n0_db"] == 4.03
