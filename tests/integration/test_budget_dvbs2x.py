import pytest
from fastapi.testclient import TestClient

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


class TestModcodsEndpoint:
    def test_default_is_dvbs2(self, client):
        assert len(client.get("/api/v1/modcods").json()) == 28

    def test_dvbs2x_lists_the_superset_with_the_extra_data(self, client):
        body = client.get("/api/v1/modcods", params={"standard": "DVB-S2X"}).json()
        assert len(body) == 67
        row = next(m for m in body if (m["modulation"], m["fec_rate"]) == ("256APSK", "3/4"))
        assert row["ideal_es_n0_db"] == 19.57 and row["csat_hard_limiter_db"] == 24.02
        assert 0.96 < row["plframe_efficiency_pilots"] < row["plframe_efficiency"] < 1
        s2_row = next(m for m in body if (m["modulation"], m["fec_rate"]) == ("QPSK", "1/2"))
        assert s2_row["csat_hard_limiter_db"] is None
        assert next(m for m in body if m["modulation"] == "128APSK")["plframe_efficiency"] is None

    def test_unknown_standard_is_422(self, client):
        assert client.get("/api/v1/modcods", params={"standard": "DVB-S3"}).status_code == 422


@pytest.fixture
def clean(budget_data):
    """High-order ModCods need a clean link: no interference or intermodulation, a large downlink dish."""
    budget_data["uplink"].pop("interference")
    budget_data["uplink"].pop("hpa_c_over_imo_dbhz")
    budget_data["downlink"].pop("interference")
    budget_data["downlink"]["site"]["antenna_diameter_m"] = 7.0
    budget_data["satellite"]["transponder"].pop("c_over_im_db")
    budget_data["satellite"]["transponder"]["carriers"] = 1
    budget_data["satellite"]["transponder"]["c_over_im_for_lone_carrier"] = False  # чистая линия: и собственных искажений нет
    return budget_data


class TestBudgetWithDvbs2x:
    def test_an_s2x_modcod_needs_the_s2x_standard(self, client, budget_data):
        budget_data["carrier"] |= {"modulation": "64APSK", "fec_rate": "7/9"}
        assert "DVB-S2" in client.post("/api/v1/budget", json=budget_data).json()["detail"]
        budget_data["carrier"]["standard"] = "DVB-S2"
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422
        budget_data["carrier"]["standard"] = "DVB-S2X"
        body = post(client, budget_data)
        assert body["derived"]["spectral_efficiency"] == pytest.approx(4.603122)
        assert body["derived"]["required_es_n0_db"] == pytest.approx(15.47)

    def test_dvbs2_modcods_give_the_same_budget_in_both_standards(self, client, budget_data):
        s2 = post(client, budget_data)
        budget_data["carrier"]["standard"] = "DVB-S2X"
        assert post(client, budget_data) == s2

    def test_higher_order_modcods_cost_more_power(self, client, clean):
        budget_data = clean
        powers = {}
        budget_data["carrier"]["standard"] = "DVB-S2X"
        for modulation, fec in (("QPSK", "11/20"), ("16APSK", "7/9"), ("64APSK", "7/9"), ("256APSK", "3/4")):
            budget_data["carrier"] |= {"modulation": modulation, "fec_rate": fec}
            powers[modulation] = post(client, budget_data)["station_power"]["hpa_power_w"]
        assert powers["QPSK"] < powers["16APSK"] < powers["64APSK"] < powers["256APSK"]

    def test_the_symbol_rate_follows_the_efficiency_and_bits_per_symbol_are_known(self, client, clean):
        budget_data = clean
        budget_data["carrier"] |= {"standard": "DVB-S2X", "modulation": "256APSK", "fec_rate": "11/15-L"}
        body = post(client, budget_data)
        # 10 Мбит/с / 5.768987 бит/симв.
        assert body["space_segment"]["symbol_rate_msps"] == pytest.approx(10 / 5.768987, abs=1e-3)
        assert body["space_segment"]["transmit_rate_mbps"] == pytest.approx(10 / 5.768987 * 8, abs=1e-3)

    def test_a_lone_carrier_is_not_driven_closer_to_saturation_than_its_modcod_allows(self, client, budget_data):
        budget_data["carrier"] |= {"standard": "DVB-S2X", "modulation": "256APSK", "fec_rate": "3/4"}
        for key in ("ibo_total_db", "obo_total_db", "c_over_im_db"):
            budget_data["satellite"]["transponder"].pop(key)
        budget_data["satellite"]["transponder"]["carriers"] = 1
        body = post(client, budget_data)
        # 256APSK требует линейного транспондера (IBO 12.5 дБ), а для запаса на downlink 2.4 м антенне нужна мощность
        # ближе к насыщению: подбор останавливается там, где несущая занимает всю мощность транспондера (как у SatMaster),
        # и запас остаётся отрицательным — линия неосуществима, энергетики транспондера не хватает
        assert body["derived"]["transponder_ibo_db"] == pytest.approx(12.5)
        assert body["space_segment"]["power_used_pct"] == pytest.approx(100.0, abs=0.05)
        assert body["link_works"] is False
        assert min(c["end_to_end"]["excess_margin_db"] for c in body["cases"][1:]) < 0

    def test_the_new_roll_offs_are_accepted(self, client, budget_data):
        budget_data["carrier"] |= {"standard": "DVB-S2X", "roll_off": 0.05}
        body = post(client, budget_data)
        assert body["space_segment"]["occupied_bandwidth_mhz"] == pytest.approx(body["space_segment"]["symbol_rate_msps"] * 1.05, abs=1e-3)

    def test_a_scenario_keeps_the_standard(self, client, budget_data):
        budget_data["carrier"] |= {"standard": "DVB-S2X", "modulation": "128APSK", "fec_rate": "3/4"}
        saved = client.post("/api/v1/scenarios", json={"name": "S2X", "request": budget_data}).json()
        assert saved["request"]["carrier"]["standard"] == "DVB-S2X"

    def test_a_modem_overrides_the_standard(self, client, db_session, synthetic_modem, budget_data):
        from app.infrastructure.db.repository import SqlAlchemyModemRepository

        budget_data["carrier"] |= {"standard": "DVB-S2X", "modem_id": SqlAlchemyModemRepository(db_session).save(synthetic_modem).id}
        assert post(client, budget_data)["derived"]["required_es_n0_db"] == pytest.approx(6.0)


class TestAnalysisWithDvbs2x:
    def test_the_modcod_table_lists_the_whole_standard(self, client, budget_data):
        budget_data["uplink"]["hpa_power_w"] = 200.0
        body = client.post("/api/v1/analysis/modcods", json={"request": budget_data}).json()
        assert len(body["rows"]) == 28
        budget_data["carrier"]["standard"] = "DVB-S2X"
        body = client.post("/api/v1/analysis/modcods", json={"request": budget_data}).json()
        assert len(body["rows"]) == 67
        assert any(r["modulation"] == "256APSK" and r["metrics"] is not None for r in body["rows"])
