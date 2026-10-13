import pytest
from fastapi.testclient import TestClient

from app.calculations.multi_carrier import c_over_im_at_obo_db
from app.infrastructure.db.session import get_session
from app.main import app


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def automatic(budget_data):
    t = budget_data["satellite"]["transponder"]
    for key in ("ibo_total_db", "obo_total_db", "c_over_im_db"):
        t.pop(key)
    return budget_data


def post(client, data, expected=200):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == expected, response.text
    return response.json()


def assumptions(body):
    return {a["key"]: a for a in body["assumptions"]}


class TestFormula:
    def test_two_db_per_db(self):
        assert c_over_im_at_obo_db(3.5) == 21.0
        assert c_over_im_at_obo_db(5.5) == pytest.approx(25.0)
        assert c_over_im_at_obo_db(2.5) == pytest.approx(19.0)

    def test_from_another_reference_point(self):
        assert c_over_im_at_obo_db(4.0, reference_c_over_im_db=18.0, reference_obo_db=3.0) == pytest.approx(20.0)


class TestMultiCarrierTransponder:
    def test_one_carrier_is_the_old_behaviour(self, client, automatic):
        single = post(client, automatic)
        automatic["satellite"]["transponder"]["carriers"] = 1
        assert post(client, automatic) == single

    def test_several_carriers_get_the_typical_point_and_its_intermodulation(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 4
        body = post(client, automatic)
        d = body["derived"]
        assert (d["transponder_ibo_db"], d["transponder_obo_db"]) == (6.0, 3.5)
        notes = assumptions(body)
        assert notes["transponder.ibo_total_db"]["source"] == "typical"
        assert notes["transponder.c_over_im_db"]["value"] == pytest.approx(21.0) and notes["transponder.c_over_im_db"]["source"] == "computed"
        for case in body["cases"]:
            assert case["downlink"]["interference"]["intermodulation_db"] == pytest.approx(21.0, abs=0.01)

    def test_the_intermodulation_costs_power_at_the_same_operating_point(self, client, automatic):
        # то же IBO/OBO, но без интермодуляции (одна несущая) и с ней (несколько несущих)
        automatic["satellite"]["transponder"] |= {"ibo_total_db": 6.0, "obo_total_db": 3.5}
        without = post(client, automatic)["station_power"]["hpa_power_w"]
        automatic["satellite"]["transponder"]["carriers"] = 4
        assert post(client, automatic)["station_power"]["hpa_power_w"] > without

    def test_c_over_im_follows_a_given_back_off_by_two_db_per_db(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "obo_total_db": 5.5, "ibo_total_db": 8.5}
        body = post(client, automatic)
        assert assumptions(body)["transponder.c_over_im_db"]["value"] == pytest.approx(25.0)

    def test_only_the_input_back_off_given_uses_the_characteristic(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "ibo_total_db": 4.5}
        body = post(client, automatic)
        # TWTA: IBO 4.5 → OBO 2.9 → C/IM = 21 + 2·(2.9 − 3.5)
        assert body["derived"]["transponder_obo_db"] == pytest.approx(2.9)
        assert assumptions(body)["transponder.c_over_im_db"]["value"] == pytest.approx(19.8, abs=0.01)

    def test_a_given_c_over_im_is_kept(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "c_over_im_db": 17.0}
        body = post(client, automatic)
        assert "transponder.c_over_im_db" not in assumptions(body)
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] == pytest.approx(17.0, abs=0.01)

    def test_given_back_off_is_never_overwritten(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "ibo_total_db": 7.0, "obo_total_db": 4.0}
        d = post(client, automatic)["derived"]
        assert (d["transponder_ibo_db"], d["transponder_obo_db"]) == (7.0, 4.0)

    def test_the_number_of_carriers_must_be_positive(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 0
        assert client.post("/api/v1/budget", json=automatic).status_code == 422

    def test_it_survives_a_scenario_roundtrip(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 5
        saved = client.post("/api/v1/scenarios", json={"name": "MC", "request": automatic}).json()
        assert saved["request"]["satellite"]["transponder"]["carriers"] == 5
