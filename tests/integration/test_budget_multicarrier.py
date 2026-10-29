import copy

import pytest
from fastapi.testclient import TestClient

from app.calculations.constants import KU_C_OVER_IM_IBO_SCALE
from app.calculations.multi_carrier import c_over_im_at_ibo_db
from app.calculations.transmitter import calculate_ibo_from_obo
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
    t["balanced"] = True  # these tests are about the operating point that follows the link (it is not the default)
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
    """The C/IM of the transponder as SatMaster Pro computes it: a function of the input back-off and the amplifier type."""

    def test_the_points_of_the_reports(self):
        # отчёты серии 2026-10-14/15 (по IBO, которое SatMaster подобрал к введённому OBO; число несущих в них разное)
        for kind, points in {
            "LTWTA": [(0.0, 10.60), (3.63, 15.07), (4.48, 16.25), (5.66, 18.17), (6.19, 19.19), (7.61, 22.57), (8.18, 24.16)],
            "TWTA": [(0.0, 11.20), (4.96, 13.65), (6.29, 14.55), (7.39, 15.40), (8.56, 16.43), (10.13, 18.02), (11.18, 19.23)],
            "SSPA": [(0.0, 10.65), (2.28, 13.95), (3.32, 16.30), (4.81, 19.87), (6.50, 23.81), (6.94, 24.79)],
        }.items():
            for ibo, c_over_im in points:
                assert c_over_im_at_ibo_db(ibo, kind) == pytest.approx(c_over_im)

    def test_between_the_points_it_is_linear_and_outside_the_nearest_slope_goes_on(self):
        assert c_over_im_at_ibo_db(2.0, "TWTA") == pytest.approx(11.20 + (13.65 - 11.20) / 4.96 * 2.0)
        assert c_over_im_at_ibo_db(14.0, "TWTA") == pytest.approx(19.23 + (19.23 - 18.02) / (11.18 - 10.13) * 2.82)
        assert c_over_im_at_ibo_db(-1.0, "SSPA") == pytest.approx(10.65 - (13.95 - 10.65) / 2.28)
        assert c_over_im_at_ibo_db(5.5, "LTWTA") == pytest.approx(17.04 + (18.17 - 17.04) / (5.66 - 5.0) * 0.5)

    def test_every_c_band_point_of_the_reports(self):
        # серия IBO 3…9 дБ для LTWTA (отчёты 24–30) и точки IBO 5 TWTA / SSPA (отчёты 19–21)
        for ibo, c_over_im in [(3.0, 14.26), (4.0, 15.56), (5.0, 17.04), (6.0, 18.81), (7.0, 21.00), (8.0, 23.65), (9.0, 26.69)]:
            assert c_over_im_at_ibo_db(ibo, "LTWTA", "C") == pytest.approx(c_over_im)
        assert c_over_im_at_ibo_db(5.0, "TWTA") == pytest.approx(13.68)
        assert c_over_im_at_ibo_db(5.0, "SSPA") == pytest.approx(20.32)

    def test_in_the_ku_band_an_ltwta_gives_more_at_the_same_input_back_off(self):
        # отчёты 84 (IBO 4.48 и 7), 3–16 / 44–46 / 67–83 (IBO 5), 32–34 (IBO 9), 85 (IBO 11): точки берутся как есть
        for ibo, c_over_im in [(4.48, 17.44), (5.0, 18.62), (7.0, 24.36), (9.0, 31.30), (11.0, 38.14)]:
            assert c_over_im_at_ibo_db(ibo, "LTWTA", "Ku") == pytest.approx(c_over_im)
            assert c_over_im_at_ibo_db(ibo, "LTWTA", "Ku") > c_over_im_at_ibo_db(ibo, "LTWTA", "C")

    def test_a_twta_and_an_sspa_give_the_same_in_ku_as_in_c(self):
        # отчёты 86–91: TWTA и SSPA в Ku при IBO 0 / OBO 3 / OBO 5 — ровно значения C-диапазона
        for kind, ibo, c_over_im in [
            ("TWTA", 0.0, 11.20), ("TWTA", 6.29, 14.55), ("TWTA", 10.13, 18.02),
            ("SSPA", 0.0, 10.65), ("SSPA", 3.32, 16.30), ("SSPA", 6.50, 23.81),
        ]:
            assert c_over_im_at_ibo_db(ibo, kind, "Ku") == c_over_im_at_ibo_db(ibo, kind, "C") == pytest.approx(c_over_im)

    def test_between_the_ku_points_an_ltwta_follows_the_c_law_at_a_scaled_input_back_off(self):
        # форма кривой — закон C при IBO × 1.165 (сам он отходит от точек Ku не более 0.35 дБ); у насыщения он и есть
        for ibo, c_over_im in [(4.48, 17.44), (5.0, 18.62), (7.0, 24.36), (9.0, 31.30), (11.0, 38.14)]:
            assert c_over_im_at_ibo_db(ibo * KU_C_OVER_IM_IBO_SCALE, "LTWTA", "C") == pytest.approx(c_over_im, abs=0.35)
        # между IBO 0 и первой точкой Ku (3.63, отчёт 92) поправка меньше 0.08 дБ
        assert c_over_im_at_ibo_db(2.0, "LTWTA", "Ku") == pytest.approx(c_over_im_at_ibo_db(2.0 * KU_C_OVER_IM_IBO_SCALE, "LTWTA", "C"), abs=0.05)
        assert c_over_im_at_ibo_db(0.0, "LTWTA", "Ku") == pytest.approx(10.60, abs=0.02)

    def test_ku_is_smooth_and_grows_with_the_input_back_off(self):
        for kind in ("TWTA", "LTWTA", "SSPA"):
            values = [c_over_im_at_ibo_db(ibo / 4, kind, "Ku") for ibo in range(0, 45)]
            assert values == sorted(values)

    def test_other_bands_take_the_c_law(self):
        assert c_over_im_at_ibo_db(4.48, "LTWTA", "Ka") == c_over_im_at_ibo_db(4.48, "LTWTA", None) == pytest.approx(16.25)

    def test_it_improves_with_the_input_back_off(self):
        for kind in ("TWTA", "LTWTA", "SSPA"):
            values = [c_over_im_at_ibo_db(ibo, kind) for ibo in (0.0, 2.0, 4.0, 6.0, 8.0, 12.0)]
            assert values == sorted(values)

    def test_the_number_of_carriers_acts_only_through_the_input_back_off(self):
        # одно и то же OBO 3 дБ: у одной несущей IBO больше, а значит и C/IM выше (отчёты 38, 42, 53: 16.25 / 18.17 / 19.19)
        got = [c_over_im_at_ibo_db(calculate_ibo_from_obo(3.0, "LTWTA", n), "LTWTA") for n in (4, 2, 1)]
        assert got == pytest.approx([16.25, 18.17, 19.19], abs=0.01)

    def test_an_unknown_type_is_rejected(self):
        with pytest.raises(ValueError):
            c_over_im_at_ibo_db(3.0, "KLYSTRON")


class TestMultiCarrierTransponder:
    def test_one_carrier_has_the_c_over_im_of_the_law_unless_switched_off(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 1
        body = post(client, automatic)
        assert body["derived"]["transponder_backoff_source"] == "spare_power"  # линии нужно мало мощности
        ibo = body["derived"]["transponder_ibo_db"]
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] == pytest.approx(c_over_im_at_ibo_db(ibo, "TWTA", "Ku"), abs=0.02)
        automatic["satellite"]["transponder"]["c_over_im_for_lone_carrier"] = False
        assert post(client, automatic)["cases"][0]["downlink"]["interference"]["intermodulation_db"] is None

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
        expected = c_over_im_at_ibo_db(d["transponder_ibo_db"], "TWTA", "Ku")  # сценарий в Ku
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

    def test_a_much_larger_power_runs_the_transponder_as_close_to_saturation_as_the_methodology_allows(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 3
        automatic["uplink"]["eirp_dbw"] = 95.0
        body = post(client, automatic)
        # ближе фиксированной точки методики (OBO 3 дБ, у TWTA с тремя несущими IBO 6.29 дБ) общий транспондер не идёт: точка ModCod
        # (QPSK: IBO 2.5 / OBO 1 дБ) — замер для одной несущей, у нескольких нелинейность уже в C/IM; доля мощности несущей
        # уже не следует за полосой — перегруз
        assert body["derived"]["transponder_ibo_db"] == pytest.approx(calculate_ibo_from_obo(3.0, "TWTA", 3), abs=0.01)
        assert body["derived"]["transponder_backoff_source"] == "power_limited"
        assert body["space_segment"]["power_used_pct"] > 100.0 and body["link_works"] is False

    def test_a_link_with_power_to_spare_stops_at_the_typical_output_back_off(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 3
        body = post(client, automatic)
        d, ss = body["derived"], body["space_segment"]
        assert d["transponder_backoff_source"] == "spare_power" and d["transponder_obo_db"] == pytest.approx(6.0)
        assert ss["power_used_pct"] < ss["bandwidth_used_pct"]  # остаток мощности остаётся у транспондера
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] == pytest.approx(c_over_im_at_ibo_db(calculate_ibo_from_obo(6.0, "TWTA", 3), "TWTA", "Ku"), abs=0.01)

    def test_a_given_back_off_is_never_balanced(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "ibo_total_db": 6.0, "obo_total_db": 3.5}
        assert post(client, automatic)["derived"]["transponder_backoff_source"] == "input"

    def test_the_intermodulation_costs_power_at_the_same_operating_point(self, client, automatic):
        # то же IBO/OBO, но без интермодуляции (одна несущая) и с ней (несколько несущих)
        automatic["satellite"]["transponder"] |= {"ibo_total_db": 6.0, "obo_total_db": 3.5, "carriers": 1, "c_over_im_for_lone_carrier": False}
        without = post(client, automatic)["station_power"]["hpa_power_w"]
        automatic["satellite"]["transponder"]["carriers"] = 4
        assert post(client, automatic)["station_power"]["hpa_power_w"] > without

    def test_c_over_im_follows_a_given_back_off_with_the_law_of_the_type_and_the_carriers(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "obo_total_db": 5.5, "ibo_total_db": 8.5}
        body = post(client, automatic)
        assert assumptions(body)["transponder.c_over_im_db"]["value"] == pytest.approx(c_over_im_at_ibo_db(8.5, "TWTA", "Ku"), abs=0.01)

    def test_only_the_input_back_off_given_uses_the_characteristic(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 3, "ibo_total_db": 4.5}
        body = post(client, automatic)
        # TWTA, несколько несущих: кривая OBO 1 ↔ IBO 0, 3 ↔ 6.29, 5 ↔ 10.13 (точки SatMaster): IBO 4.5 → OBO 2.43; C/IM по IBO 4.5
        assert body["derived"]["transponder_obo_db"] == pytest.approx(1.0 + 4.5 / 6.29 * 2.0, abs=0.01)
        assert assumptions(body)["transponder.c_over_im_db"]["value"] == pytest.approx(c_over_im_at_ibo_db(4.5, "TWTA", "Ku"), abs=0.02)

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
        # одна несущая: C/IM по закону усилителя для её IBO, как у SatMaster
        assert notes["transponder.c_over_im_db"]["value"] is not None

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
        # пользователь сказал «одна»: интермодуляции других несущих нет, C/IM — собственные искажения по закону (как SatMaster)
        ibo = body["derived"]["transponder_ibo_db"]
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] == pytest.approx(c_over_im_at_ibo_db(ibo, "TWTA", "Ku"), abs=0.02)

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
    """The default is the fixed methodology point, as in SatMaster; the point that follows the link (OBO 6 dB deepest) on request."""

    def test_by_default_the_point_is_the_fixed_one_of_the_methodology(self, client, demanding):
        del demanding["satellite"]["transponder"]["balanced"]
        demanding["satellite"]["transponder"]["carriers"] = 4
        d = post(client, demanding)["derived"]
        assert (d["transponder_obo_db"], d["transponder_backoff_source"]) == (3.0, "typical")

    def test_the_point_that_follows_the_link_does_not_depend_on_a_fixed_pair(self, client, demanding):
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
        # TWTA, 4 несущих, OBO 3 → IBO 6.29: 14.55 и в Ku (отчёт 87), и в C (отчёт 40)
        assert assumptions(body)["transponder.c_over_im_db"]["value"] == pytest.approx(14.55, abs=0.01)
        assert body["cases"][0]["downlink"]["interference"]["intermodulation_db"] == pytest.approx(14.55, abs=0.01)
        automatic["satellite"]["transponder"]["type"] = "LTWTA"  # IBO 4.48: в Ku 17.44 (прежний отчёт 84), в C 16.25
        assert assumptions(post(client, automatic))["transponder.c_over_im_db"]["value"] == pytest.approx(17.44, abs=0.01)
        automatic["uplink"]["site"]["frequency_ghz"], automatic["downlink"]["site"]["frequency_ghz"] = 6.0, 4.0
        assert assumptions(post(client, automatic))["transponder.c_over_im_db"]["value"] == pytest.approx(16.25, abs=0.01)

    def test_a_lone_carrier_with_the_fixed_point_gets_the_point_of_its_modcod(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 41.0
        automatic["satellite"]["transponder"]["balanced"] = False
        d = post(client, automatic)["derived"]
        assert (d["transponder_ibo_db"], d["transponder_obo_db"], d["transponder_backoff_source"]) == (2.5, 1.0, "modcod")

    def test_a_lone_carrier_that_follows_the_link_does_not_get_the_shared_point(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 41.0
        d = post(client, automatic)["derived"]
        assert d["transponder_ibo_db"] != 5.0 and d["transponder_backoff_source"] == "spare_power"

    def test_the_power_balance_is_there_when_the_point_follows_the_link(self, client, demanding):
        demanding["satellite"]["transponder"]["carriers"] = 4
        ss = post(client, demanding)["space_segment"]
        assert ss["power_used_pct"] == pytest.approx(ss["bandwidth_used_pct"], abs=0.05)

    def test_by_default_peb_follows_the_link_and_is_not_equal_to_bw(self, client, demanding):
        del demanding["satellite"]["transponder"]["balanced"]
        demanding["satellite"]["transponder"]["carriers"] = 4
        ss = post(client, demanding)["space_segment"]
        assert abs(ss["power_used_pct"] - ss["bandwidth_used_pct"]) > 1.0

    def test_without_the_balance_the_demanding_link_overloads_the_fixed_point(self, client, demanding):
        demanding["downlink"]["site"]["antenna_diameter_m"] = 1.2
        demanding["satellite"]["transponder"] |= {"carriers": 4, "balanced": False}
        ss = post(client, demanding)["space_segment"]
        assert ss["power_used_pct"] > ss["bandwidth_used_pct"]

    def test_a_given_ibo_or_obo_wins_over_both(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 4, "obo_total_db": 4.0}
        d = post(client, automatic)["derived"]
        assert d["transponder_obo_db"] == 4.0 and d["transponder_backoff_source"] == "curve"
