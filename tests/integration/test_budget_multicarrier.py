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


@pytest.fixture
def demanding(automatic):
    """
    8PSK 3/4 on a 2.4 m dish: the link needs about as much power as the bandwidth share gives (balanced region). With
    the intermodulation of SatMaster (TWTA, 4 carriers: 14.5 dB at OBO 3 dB) a 1.2 m dish already drives the point to the
    limit of the ModCod.
    """
    automatic["downlink"]["site"]["antenna_diameter_m"] = 2.4
    automatic["carrier"] |= {"modulation": "8PSK", "fec_rate": "3/4"}
    return automatic


def post(client, data, expected=200):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == expected, response.text
    return response.json()


def assumptions(body):
    return {a["key"]: a for a in body["assumptions"]}


class TestFormula:
    """The C/IM of the transponder as SatMaster Pro computes it (reports 37–43 of the series of 2026-10-14)."""

    def test_the_ltwta_curve_with_four_carriers(self):
        for obo, c_over_im in [(1.0, 10.60), (3.0, 16.25), (5.0, 22.57)]:
            assert c_over_im_at_obo_db(obo, "LTWTA", 4) == pytest.approx(c_over_im)

    def test_between_the_points_it_is_linear_and_outside_the_nearest_slope_goes_on(self):
        assert c_over_im_at_obo_db(2.0, "LTWTA", 4) == pytest.approx((10.60 + 16.25) / 2)
        assert c_over_im_at_obo_db(6.0, "LTWTA", 4) == pytest.approx(22.57 + (22.57 - 16.25) / 2)
        assert c_over_im_at_obo_db(0.0, "LTWTA", 4) == pytest.approx(10.60 - (16.25 - 10.60) / 2)

    def test_the_other_amplifiers_at_obo_3(self):
        assert c_over_im_at_obo_db(3.0, "TWTA", 4) == pytest.approx(14.55)
        assert c_over_im_at_obo_db(3.0, "SSPA", 4) == pytest.approx(16.30)

    def test_fewer_carriers_less_intermodulation(self):
        assert c_over_im_at_obo_db(3.0, "LTWTA", 1) == pytest.approx(19.19)
        one, two, four, eight = (c_over_im_at_obo_db(3.0, "LTWTA", n) for n in (1, 2, 4, 8))
        assert one > two > four > eight
        assert one - four == pytest.approx(2.94, abs=0.01)

    def test_unknown_type_and_zero_carriers_are_rejected(self):
        with pytest.raises(ValueError):
            c_over_im_at_obo_db(3.0, "KLYSTRON", 4)
        with pytest.raises(ValueError):
            c_over_im_at_obo_db(3.0, "TWTA", 0)


class TestMultiCarrierTransponder:
    def test_one_carrier_has_no_intermodulation(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 1
        body = post(client, automatic)
        assert body["derived"]["transponder_backoff_source"] == "spare_power"  # линии нужно мало мощности
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] is None

    def test_several_carriers_get_a_balanced_point_and_its_intermodulation(self, client, demanding):
        demanding["satellite"]["transponder"]["carriers"] = 4
        body = post(client, demanding)
        d, ss = body["derived"], body["space_segment"]
        assert d["transponder_backoff_source"] == "balanced"
        # доля мощности несущей равна доле её полосы
        assert ss["power_used_pct"] == pytest.approx(ss["bandwidth_used_pct"], abs=0.05)
        assert ss["power_equivalent_bandwidth_mhz"] == pytest.approx(ss["allocated_bandwidth_mhz"], abs=0.02)
        notes = assumptions(body)
        assert "доле полосы" in notes["transponder.operating_point"]["value"] and notes["transponder.operating_point"]["source"] == "computed"
        assert notes["transponder.c_over_im_db"]["source"] == "typical"
        # C/IM следует за OBO, типом усилителя и числом несущих (закон SatMaster)
        expected = c_over_im_at_obo_db(d["transponder_obo_db"], "TWTA", 4)
        for case in body["cases"]:
            assert case["downlink"]["interference"]["intermodulation_db"] == pytest.approx(expected, abs=0.02)

    def test_the_balanced_point_follows_the_characteristic_of_the_amplifier(self, client, demanding):
        from app.calculations.transmitter import calculate_obo_from_ibo

        demanding["satellite"]["transponder"]["carriers"] = 3
        d = post(client, demanding)["derived"]
        assert d["transponder_backoff_source"] == "balanced"
        assert d["transponder_obo_db"] == pytest.approx(calculate_obo_from_ibo(d["transponder_ibo_db"], "TWTA"), abs=0.01)

    def test_a_wider_carrier_gets_a_larger_share_of_the_power(self, client, demanding):
        shares = []
        for rate in (10.0, 20.0, 30.0):
            demanding["satellite"]["transponder"]["carriers"] = 3
            demanding["carrier"]["information_rate_mbps"] = rate
            body = post(client, demanding)
            shares.append(body["space_segment"]["power_used_pct"])
            assert body["space_segment"]["power_used_pct"] == pytest.approx(body["space_segment"]["bandwidth_used_pct"], abs=0.05)
        assert shares == sorted(shares)

    def test_with_the_power_given_the_balanced_point_is_set_from_it(self, client, demanding):
        demanding["satellite"]["transponder"]["carriers"] = 3
        sized = post(client, copy.deepcopy(demanding))
        demanding["uplink"]["hpa_power_w"] = sized["station_power"]["hpa_power_w"]
        body = post(client, demanding)
        ss = body["space_segment"]
        assert body["mode"] == "hpa_power" and body["derived"]["transponder_backoff_source"] == "balanced"
        assert ss["power_used_pct"] == pytest.approx(ss["bandwidth_used_pct"], abs=0.05)

    def test_a_much_larger_power_runs_the_transponder_as_close_to_saturation_as_the_modcod_allows(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 3
        automatic["uplink"]["eirp_dbw"] = 95.0
        body = post(client, automatic)
        # ближе точки ModCod (QPSK: IBO 2.5 / OBO 1 дБ) не идём; доля мощности несущей уже не следует за полосой — перегруз
        assert body["derived"]["transponder_ibo_db"] == pytest.approx(2.5, abs=0.01)
        assert body["derived"]["transponder_backoff_source"] == "power_limited"
        assert body["space_segment"]["power_used_pct"] > 100.0 and body["link_works"] is False

    def test_a_link_with_power_to_spare_stops_at_the_typical_output_back_off(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 3
        body = post(client, automatic)
        d, ss = body["derived"], body["space_segment"]
        assert d["transponder_backoff_source"] == "spare_power" and d["transponder_obo_db"] == pytest.approx(6.0)
        assert ss["power_used_pct"] < ss["bandwidth_used_pct"]  # остаток мощности остаётся у транспондера
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] == pytest.approx(c_over_im_at_obo_db(6.0, "TWTA", 3), abs=0.01)

    def test_a_given_back_off_is_never_balanced(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "ibo_total_db": 6.0, "obo_total_db": 3.5}
        assert post(client, automatic)["derived"]["transponder_backoff_source"] == "input"

    def test_the_intermodulation_costs_power_at_the_same_operating_point(self, client, automatic):
        # то же IBO/OBO, но без интермодуляции (одна несущая) и с ней (несколько несущих)
        automatic["satellite"]["transponder"] |= {"ibo_total_db": 6.0, "obo_total_db": 3.5, "carriers": 1}
        without = post(client, automatic)["station_power"]["hpa_power_w"]
        automatic["satellite"]["transponder"]["carriers"] = 4
        assert post(client, automatic)["station_power"]["hpa_power_w"] > without

    def test_c_over_im_follows_a_given_back_off_with_the_law_of_the_type_and_the_carriers(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "obo_total_db": 5.5, "ibo_total_db": 8.5}
        body = post(client, automatic)
        assert assumptions(body)["transponder.c_over_im_db"]["value"] == pytest.approx(c_over_im_at_obo_db(5.5, "TWTA", 3), abs=0.01)

    def test_only_the_input_back_off_given_uses_the_characteristic(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "ibo_total_db": 4.5}
        body = post(client, automatic)
        # TWTA, несколько несущих (SatMaster: OBO 1.0 при насыщении, 3.0 при IBO 6.29): IBO 4.5 → OBO 2.43
        assert body["derived"]["transponder_obo_db"] == pytest.approx(2.43, abs=0.01)
        assert assumptions(body)["transponder.c_over_im_db"]["value"] == pytest.approx(c_over_im_at_obo_db(2.43, "TWTA", 3), abs=0.02)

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

    def test_a_carrier_on_the_whole_transponder_is_alone(self, client, automatic):
        body = post(client, self.whole_transponder(automatic))
        d = body["derived"]
        assert d["transponder_backoff_source"] == "spare_power"  # линии 2.4 м нужно мало мощности
        notes = assumptions(body)
        assert "одна" in notes["transponder.carriers"]["value"]
        assert "transponder.c_over_im_db" in notes and notes["transponder.c_over_im_db"]["value"] is None  # интермодуляции нет

    def test_a_lone_carrier_that_needs_the_power_has_the_equivalent_bandwidth_of_the_transponder(self, client, automatic):
        automatic["downlink"]["site"]["antenna_diameter_m"] = 0.6
        automatic["carrier"]["information_rate_mbps"] = 30.0
        automatic["satellite"]["transponder"]["carriers"] = 1
        body = post(client, automatic)
        assert body["derived"]["transponder_backoff_source"] == "balanced"
        assert body["space_segment"]["power_equivalent_bandwidth_mhz"] == pytest.approx(36.0, abs=0.01)

    def test_a_narrower_carrier_shares_the_transponder(self, client, automatic):
        body = post(client, automatic)  # 10 Мбит/с — четверть транспондера
        assert body["derived"]["transponder_obo_db"] == 6.0 and body["derived"]["transponder_backoff_source"] == "spare_power"
        assert "несколько" in assumptions(body)["transponder.carriers"]["value"]
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] is not None

    def test_the_rate_given_as_a_symbol_rate_or_a_bandwidth_is_known_too(self, client, automatic):
        automatic["carrier"].update(information_rate_mbps=None, symbol_rate_msps=6.0)
        body = post(client, automatic)
        assert body["derived"]["transponder_obo_db"] == 6.0
        assert "несколько" in assumptions(body)["transponder.carriers"]["value"]
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] is not None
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
        assert body["derived"]["transponder_backoff_source"] == "spare_power" and "transponder.carriers" not in assumptions(body)
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] is None  # пользователь сказал «одна»: интермодуляции нет

    def test_while_the_rate_is_searched_the_decision_does_not_jump(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = None
        automatic["uplink"]["hpa_power_w"] = 100.0
        automatic["solve_for"] = "information_rate"
        body = post(client, automatic)
        # поиск ведётся для одной несущей на весь транспондер, даже если найденная скорость уже полосы
        assert body["derived"]["transponder_backoff_source"] in ("balanced", "spare_power")
        assert "одна" in assumptions(body)["transponder.carriers"]["value"]
        check = copy.deepcopy(automatic)
        check.pop("solve_for")
        check["carrier"]["information_rate_mbps"] = body["solution"]["value"]
        check["satellite"]["transponder"]["carriers"] = 1
        assert post(client, check)["station_power"]["hpa_power_w"] == pytest.approx(100.0, rel=0.01)


class TestDefaultPointOfASharedTransponder:
    """The point follows the link; OBO 6 dB is its deepest limit; the fixed methodology point on request."""

    def test_the_default_does_not_depend_on_a_fixed_pair(self, client, demanding):
        demanding["satellite"]["transponder"]["carriers"] = 4
        d = post(client, demanding)["derived"]
        assert d["transponder_backoff_source"] == "balanced" and abs(d["transponder_obo_db"] - 3.0) > 0.05

    def test_the_fixed_point_is_obo_3_with_the_input_back_off_of_the_characteristic(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 4, "balanced": False}
        body = post(client, automatic)
        d = body["derived"]
        # как в SatMaster: OBO 3 дБ вводится, IBO — AUTO по кривой усилителя (несколько несущих: TWTA 6.29, LTWTA 4.48, SSPA 3.32 дБ)
        assert (d["transponder_obo_db"], d["transponder_backoff_source"]) == (3.0, "typical")
        assert d["transponder_ibo_db"] == pytest.approx(6.29, abs=0.01)
        notes = assumptions(body)
        assert notes["transponder.obo_total_db"]["value"] == 3.0 and notes["transponder.obo_total_db"]["source"] == "typical"
        assert notes["transponder.ibo_total_db"]["value"] == pytest.approx(6.29, abs=0.01)
        assert notes["transponder.ibo_total_db"]["source"] == "computed"
        automatic["satellite"]["transponder"]["type"] = "LTWTA"
        assert post(client, automatic)["derived"]["transponder_ibo_db"] == pytest.approx(4.48, abs=0.01)

    def test_the_c_over_im_follows_the_output_back_off_of_the_fixed_point(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 4, "balanced": False}
        body = post(client, automatic)
        assert assumptions(body)["transponder.c_over_im_db"]["value"] == pytest.approx(14.55, abs=0.01)  # TWTA, 4 несущих, OBO 3
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] == pytest.approx(14.55, abs=0.01)

    def test_a_lone_carrier_with_the_fixed_point_gets_the_point_of_its_modcod(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 41.0
        automatic["satellite"]["transponder"]["balanced"] = False
        d = post(client, automatic)["derived"]
        assert (d["transponder_ibo_db"], d["transponder_obo_db"], d["transponder_backoff_source"]) == (2.5, 1.0, "modcod")

    def test_a_lone_carrier_does_not_get_the_shared_point(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 41.0
        d = post(client, automatic)["derived"]
        assert d["transponder_ibo_db"] != 5.0 and d["transponder_backoff_source"] == "spare_power"

    def test_the_power_balance_is_the_default(self, client, demanding):
        demanding["satellite"]["transponder"]["carriers"] = 4
        ss = post(client, demanding)["space_segment"]
        assert ss["power_used_pct"] == pytest.approx(ss["bandwidth_used_pct"], abs=0.05)

    def test_without_the_balance_the_demanding_link_overloads_the_fixed_point(self, client, demanding):
        demanding["downlink"]["site"]["antenna_diameter_m"] = 1.2
        demanding["satellite"]["transponder"] |= {"carriers": 4, "balanced": False}
        ss = post(client, demanding)["space_segment"]
        assert ss["power_used_pct"] > ss["bandwidth_used_pct"]

    def test_a_given_ibo_or_obo_wins_over_both(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 4, "obo_total_db": 4.0}
        d = post(client, automatic)["derived"]
        assert d["transponder_obo_db"] == 4.0 and d["transponder_backoff_source"] == "curve"
