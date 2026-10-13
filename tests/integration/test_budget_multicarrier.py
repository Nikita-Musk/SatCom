import copy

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
    def test_one_carrier_has_the_single_carrier_point_and_no_intermodulation(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 1
        body = post(client, automatic)
        assert body["derived"]["transponder_backoff_source"] == "balanced"
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] is None

    def test_several_carriers_get_a_balanced_point_and_its_intermodulation(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 4, "balanced": True}
        body = post(client, automatic)
        d, ss = body["derived"], body["space_segment"]
        assert d["transponder_backoff_source"] == "balanced"
        # доля мощности несущей равна доле её полосы
        assert ss["power_used_pct"] == pytest.approx(ss["bandwidth_used_pct"], abs=0.05)
        assert ss["power_equivalent_bandwidth_mhz"] == pytest.approx(ss["allocated_bandwidth_mhz"], abs=0.02)
        notes = assumptions(body)
        assert "баланс" in notes["transponder.operating_point"]["value"] and notes["transponder.operating_point"]["source"] == "computed"
        assert notes["transponder.c_over_im_db"]["source"] == "typical"
        # C/IM следует за OBO: 21 дБ при 3.5 дБ, +2 дБ на каждый дБ
        expected = 21.0 + 2.0 * (d["transponder_obo_db"] - 3.5)
        for case in body["cases"]:
            assert case["downlink"]["interference"]["intermodulation_db"] == pytest.approx(expected, abs=0.02)

    def test_the_balanced_point_follows_the_characteristic_of_the_amplifier(self, client, automatic):
        from app.calculations.transmitter import calculate_obo_from_ibo

        automatic["satellite"]["transponder"] |= {"carriers": 3, "balanced": True}
        d = post(client, automatic)["derived"]
        assert d["transponder_obo_db"] == pytest.approx(calculate_obo_from_ibo(d["transponder_ibo_db"], "TWTA"), abs=0.01)

    def test_a_wider_carrier_gets_a_larger_share_of_the_power(self, client, automatic):
        shares = []
        for rate in (10.0, 20.0, 30.0):
            automatic["satellite"]["transponder"] |= {"carriers": 3, "balanced": True}
            automatic["carrier"]["information_rate_mbps"] = rate
            body = post(client, automatic)
            shares.append(body["space_segment"]["power_used_pct"])
            assert body["space_segment"]["power_used_pct"] == pytest.approx(body["space_segment"]["bandwidth_used_pct"], abs=0.05)
        assert shares == sorted(shares)

    def test_with_the_power_given_the_balanced_point_is_set_from_it(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "balanced": True}
        automatic["uplink"]["hpa_power_w"] = 5.0
        body = post(client, automatic)
        ss = body["space_segment"]
        assert body["mode"] == "hpa_power" and body["derived"]["transponder_backoff_source"] == "balanced"
        assert ss["power_used_pct"] == pytest.approx(ss["bandwidth_used_pct"], abs=0.05)

    def test_a_much_larger_power_runs_the_transponder_to_saturation_and_the_share_stops_following(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "balanced": True}
        automatic["uplink"]["eirp_dbw"] = 95.0
        d = post(client, automatic)["derived"]
        assert d["transponder_ibo_db"] == 0.0

    def test_a_given_back_off_is_never_balanced(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "ibo_total_db": 6.0, "obo_total_db": 3.5}
        assert post(client, automatic)["derived"]["transponder_backoff_source"] == "input"

    def test_the_intermodulation_costs_power_at_the_same_operating_point(self, client, automatic):
        # то же IBO/OBO, но без интермодуляции (одна несущая) и с ней (несколько несущих)
        automatic["satellite"]["transponder"] |= {"ibo_total_db": 6.0, "obo_total_db": 3.5, "carriers": 1}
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


class TestSingleOrSharedDecidedByTheBand:
    """Without the number of carriers: a carrier that takes the whole transponder is alone in it."""

    def whole_transponder(self, data):
        # QPSK 3/4: η = 1.487 → 36 МГц / 1.3 (spacing) ≈ 27.7 Мбод ≈ 41 Мбит/с занимают весь транспондер
        data["carrier"]["information_rate_mbps"] = 41.0
        return data

    def test_a_carrier_on_the_whole_transponder_is_alone_and_takes_all_its_power(self, client, automatic):
        body = post(client, self.whole_transponder(automatic))
        d, ss = body["derived"], body["space_segment"]
        # рабочая точка следует за EIRP несущей: вся мощность транспондера её, PEB равен полосе транспондера
        assert d["transponder_backoff_source"] == "balanced" and d["transponder_obo_db"] < d["transponder_ibo_db"]
        assert ss["power_equivalent_bandwidth_mhz"] == pytest.approx(36.0, abs=0.01) and ss["fits_transponder"] is True
        notes = assumptions(body)
        assert "одна" in notes["transponder.carriers"]["value"]
        assert "transponder.c_over_im_db" in notes and notes["transponder.c_over_im_db"]["value"] is None  # интермодуляции нет

    def test_a_narrower_carrier_shares_the_transponder(self, client, automatic):
        body = post(client, automatic)  # 10 Мбит/с — четверть транспондера
        assert (body["derived"]["transponder_ibo_db"], body["derived"]["transponder_obo_db"]) == (5.0, 3.0)
        assert "несколько" in assumptions(body)["transponder.carriers"]["value"]
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] is not None

    def test_the_rate_given_as_a_symbol_rate_or_a_bandwidth_is_known_too(self, client, automatic):
        automatic["carrier"].update(information_rate_mbps=None, symbol_rate_msps=6.0)
        body = post(client, automatic)
        assert (body["derived"]["transponder_ibo_db"], body["derived"]["transponder_obo_db"]) == (5.0, 3.0)
        assert "несколько" in assumptions(body)["transponder.carriers"]["value"]
        automatic["carrier"].update(symbol_rate_msps=None, occupied_bandwidth_mhz=8.0)
        assert "несколько" in assumptions(post(client, automatic))["transponder.carriers"]["value"]

    def test_the_boundary_is_90_percent_of_the_transponder(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 41.0  # выделено ≈ 33.1 МГц ≈ 92 % (расстояние между несущими 1 + roll-off)
        assert "одна" in assumptions(post(client, automatic))["transponder.carriers"]["value"]
        automatic["carrier"]["information_rate_mbps"] = 38.0  # выделено ≈ 30.7 МГц ≈ 85 %
        assert "несколько" in assumptions(post(client, automatic))["transponder.carriers"]["value"]

    def test_the_given_number_of_carriers_wins(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 1
        body = post(client, automatic)  # узкая несущая, но пользователь сказал «одна»
        assert body["derived"]["transponder_backoff_source"] == "balanced" and "transponder.carriers" not in assumptions(body)

    def test_while_the_rate_is_searched_the_decision_does_not_jump(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = None
        automatic["uplink"]["hpa_power_w"] = 100.0
        automatic["solve_for"] = "information_rate"
        body = post(client, automatic)
        # поиск ведётся для одной несущей на весь транспондер, даже если найденная скорость уже полосы
        assert body["derived"]["transponder_backoff_source"] == "balanced"
        assert "одна" in assumptions(body)["transponder.carriers"]["value"]
        check = copy.deepcopy(automatic)
        check.pop("solve_for")
        check["carrier"]["information_rate_mbps"] = body["solution"]["value"]
        check["satellite"]["transponder"]["carriers"] = 1
        assert post(client, check)["station_power"]["hpa_power_w"] == pytest.approx(100.0, rel=0.01)


class TestDefaultPointOfASharedTransponder:
    """IBO 5 dB / OBO 3 dB for a carrier that shares the transponder; the balanced point only on request."""

    def test_default_is_ibo_5_obo_3(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 4
        body = post(client, automatic)
        d = body["derived"]
        assert (d["transponder_ibo_db"], d["transponder_obo_db"], d["transponder_backoff_source"]) == (5.0, 3.0, "typical")
        notes = assumptions(body)
        assert notes["transponder.ibo_total_db"]["value"] == 5.0 and notes["transponder.obo_total_db"]["value"] == 3.0
        assert notes["transponder.ibo_total_db"]["source"] == "typical"

    def test_the_c_over_im_follows_the_output_back_off(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 4
        body = post(client, automatic)
        assert assumptions(body)["transponder.c_over_im_db"]["value"] == pytest.approx(21.0 + 2.0 * (3.0 - 3.5))
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] == pytest.approx(20.0, abs=0.01)

    def test_a_single_carrier_on_the_whole_transponder_does_not_get_it(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 41.0
        d = post(client, automatic)["derived"]
        assert d["transponder_backoff_source"] == "balanced" and d["transponder_ibo_db"] != 5.0

    def test_the_balanced_point_is_not_chosen_without_asking(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 4
        assert post(client, automatic)["derived"]["transponder_backoff_source"] != "balanced"

    def test_balanced_on_request_gives_equal_shares(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 4, "balanced": True}
        ss = post(client, automatic)["space_segment"]
        assert ss["power_used_pct"] == pytest.approx(ss["bandwidth_used_pct"], abs=0.05)

    def test_a_given_ibo_or_obo_wins_over_both(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 4, "balanced": True, "obo_total_db": 4.0}
        d = post(client, automatic)["derived"]
        assert d["transponder_obo_db"] == 4.0 and d["transponder_backoff_source"] == "curve"
