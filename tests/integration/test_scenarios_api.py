import pytest
from fastapi.testclient import TestClient

from app.domain.scenario import Scenario
from app.infrastructure.db.repository import SqlAlchemyScenarioRepository
from app.infrastructure.db.session import get_session
from app.main import app


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def create(client, data, name="Сценарий", description=""):
    return client.post("/api/v1/scenarios", json={"name": name, "description": description, "request": data})


class TestScenarioEndpoints:
    def test_create_and_get_roundtrip(self, client, budget_data):
        response = create(client, budget_data, description="шлюз")
        assert response.status_code == 201
        created = response.json()
        assert created["name"] == "Сценарий" and created["description"] == "шлюз" and created["legacy"] is False
        fetched = client.get(f"/api/v1/scenarios/{created['id']}").json()
        assert fetched["request"]["uplink"]["site"]["latitude_deg"] == 5.0
        assert fetched["request"]["carrier"]["modulation"] == "QPSK"
        assert fetched["request"]["availability"]["overall_pct"] == 99.5

    def test_optional_fields_stay_empty_so_they_remain_AUTO(self, client, budget_data):
        data = {k: v for k, v in budget_data.items()}
        data["uplink"] = {"site": {"latitude_deg": 5.0, "longitude_deg": 35.0, "frequency_ghz": 14.2, "antenna_diameter_m": 3.7}}
        saved = create(client, data).json()
        assert saved["request"]["uplink"]["site"]["coupling_loss_db"] is None
        assert saved["request"]["uplink"]["interference"] is None

    def test_a_saved_scenario_can_be_calculated_again(self, client, budget_data):
        saved = create(client, budget_data).json()
        direct = client.post("/api/v1/budget", json=budget_data).json()
        again = client.post("/api/v1/budget", json=saved["request"]).json()
        assert again == direct

    def test_list_has_no_requests(self, client, budget_data):
        create(client, budget_data, "A")
        create(client, budget_data, "B")
        listing = client.get("/api/v1/scenarios").json()
        assert sorted(s["name"] for s in listing) == ["A", "B"]
        assert "request" not in listing[0]

    def test_duplicate_name_is_409(self, client, budget_data):
        create(client, budget_data, "A")
        response = create(client, budget_data, "A")
        assert response.status_code == 409
        assert "already exists" in response.json()["detail"]

    def test_invalid_request_body_is_not_saved(self, client, budget_data):
        del budget_data["satellite"]
        assert create(client, budget_data).status_code == 422
        assert client.get("/api/v1/scenarios").json() == []

    def test_empty_name_is_422(self, client, budget_data):
        assert create(client, budget_data, name="").status_code == 422

    def test_update(self, client, budget_data):
        saved = create(client, budget_data, "A").json()
        budget_data["uplink"]["hpa_power_w"] = 200.0
        response = client.put(
            f"/api/v1/scenarios/{saved['id']}", json={"name": "A2", "description": "x", "request": budget_data}
        )
        assert response.status_code == 200
        assert response.json()["name"] == "A2"
        assert response.json()["request"]["uplink"]["hpa_power_w"] == 200.0

    def test_update_missing_is_404(self, client, budget_data):
        assert client.put("/api/v1/scenarios/999", json={"name": "A", "request": budget_data}).status_code == 404

    def test_update_to_a_taken_name_is_409(self, client, budget_data):
        create(client, budget_data, "A")
        b = create(client, budget_data, "B").json()
        assert client.put(f"/api/v1/scenarios/{b['id']}", json={"name": "A", "request": budget_data}).status_code == 409

    def test_delete(self, client, budget_data):
        saved = create(client, budget_data).json()
        assert client.delete(f"/api/v1/scenarios/{saved['id']}").status_code == 204
        assert client.get(f"/api/v1/scenarios/{saved['id']}").status_code == 404
        assert client.delete(f"/api/v1/scenarios/{saved['id']}").status_code == 404

    def test_get_missing_is_404(self, client):
        assert client.get("/api/v1/scenarios/999").status_code == 404


class TestLegacyScenarios:
    """Scenarios saved before the switch to the carrier budget have another structure."""

    @pytest.fixture
    def legacy_id(self, db_session):
        saved = SqlAlchemyScenarioRepository(db_session).add(
            Scenario("Старый", {"transmit_side": {"tx_power_w": 100}, "link_params": {}}, "до перехода")
        )
        assert saved.id is not None
        return saved.id

    def test_the_list_still_works(self, client, legacy_id):
        assert [s["name"] for s in client.get("/api/v1/scenarios").json()] == ["Старый"]

    def test_opening_does_not_fail_but_says_it_is_old(self, client, legacy_id):
        body = client.get(f"/api/v1/scenarios/{legacy_id}").json()
        assert body["legacy"] is True and body["request"] is None

    def test_it_can_be_overwritten_with_the_new_format(self, client, legacy_id, budget_data):
        response = client.put(f"/api/v1/scenarios/{legacy_id}", json={"name": "Старый", "request": budget_data})
        assert response.status_code == 200 and response.json()["legacy"] is False

    def test_it_can_be_deleted(self, client, legacy_id):
        assert client.delete(f"/api/v1/scenarios/{legacy_id}").status_code == 204


class TestScenariosSavedBeforeTheStandardWasRequired:
    def test_they_open_as_dvbs2(self, client, db_session, budget_data):
        del budget_data["carrier"]["standard"]
        saved = SqlAlchemyScenarioRepository(db_session).add(Scenario("Без стандарта", budget_data))
        body = client.get(f"/api/v1/scenarios/{saved.id}").json()
        assert body["legacy"] is False and body["request"]["carrier"]["standard"] == "DVB-S2"

    def test_a_new_one_without_the_standard_is_rejected(self, client, budget_data):
        del budget_data["carrier"]["standard"]
        assert create(client, budget_data).status_code == 422
