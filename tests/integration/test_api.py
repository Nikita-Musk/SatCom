import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.repository import SqlAlchemyModemRepository
from app.infrastructure.db.session import get_session
from app.main import app
from app.version import __version__


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestHealth:
    def test_health(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "version": __version__, "database": "ok"}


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
