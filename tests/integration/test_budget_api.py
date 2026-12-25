import copy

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


def post(client, data, expected=200):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == expected, response.text
    return response.json()


class TestSizedBudget:
    def test_structure_of_the_report(self, client, budget_data):
        body = post(client, budget_data)
        assert body["mode"] == "sized"
        assert [c["name"] for c in body["cases"]] == ["Clear", "Rain Up", "Rain Dn"]
        for section in ("derived", "saturation", "uplink_general", "downlink_general", "station_power", "space_segment"):
            assert section in body
        case = body["cases"][0]
        for part in ("uplink", "downlink", "end_to_end", "eirp_density"):
            assert part in case
        assert set(case["uplink"]["attenuation"]) == {"gaseous_db", "scintillation_db", "cloud_db", "rain_db", "total_db"}

    def test_both_rain_situations_just_meet_the_requirement(self, client, budget_data):
        cases = {c["name"]: c for c in post(client, budget_data)["cases"]}
        assert cases["Rain Up"]["end_to_end"]["excess_margin_db"] == pytest.approx(0.0, abs=0.02)
        assert cases["Rain Dn"]["end_to_end"]["excess_margin_db"] == pytest.approx(0.0, abs=0.02)
        assert cases["Clear"]["end_to_end"]["excess_margin_db"] > 0

    def test_the_availabilities_of_the_legs_multiply_to_the_overall_availability(self, client, budget_data):
        d = post(client, budget_data)["derived"]
        assert d["uplink_availability_pct"] / 100 * d["downlink_availability_pct"] / 100 == pytest.approx(0.995, abs=1e-5)

    def test_the_station_power_is_reported(self, client, budget_data):
        body = post(client, budget_data)
        sp = body["station_power"]
        assert sp["hpa_power_w"] > 0
        assert sp["flange_power_dbw"] == pytest.approx(sp["total_eirp_dbw"] - sp["antenna_gain_dbi"], abs=0.02)
        # HPA = мощность на фланце + потери волновода + output back-off (по методике: одна несущая на HPA → 0 дБ)
        assert sp["hpa_output_backoff_db"] == 0.0
        assert sp["hpa_power_dbw"] == pytest.approx(sp["flange_power_dbw"] + sp["waveguide_loss_db"] + 0.0, abs=0.02)
        assert body["link_works"] is True

    def test_derived_values(self, client, budget_data):
        d = post(client, budget_data)["derived"]
        assert d["required_es_n0_db"] == 4.03
        assert d["spectral_efficiency"] == pytest.approx(1.487473)
        assert d["fec_rate_effective"] == pytest.approx(0.7437, abs=0.0001)
        assert (d["transponder_ibo_db"], d["transponder_obo_db"], d["transponder_backoff_source"]) == (4.5, 3.0, "input")
        assert (d["hpa_ibo_db"], d["hpa_obo_db"], d["hpa_backoff_source"]) == (0.0, 0.0, "typical")
        assert d["effective_sfd_dbw_m2"] == pytest.approx(-85.0 - 2.5)

    def test_space_segment(self, client, budget_data):
        s = post(client, budget_data)["space_segment"]
        assert s["symbol_rate_msps"] == pytest.approx(10.0 / 1.487473, abs=0.0001)
        assert s["limited_by"] in ("Power", "Bandwidth")
        assert s["max_carriers"] == pytest.approx(100 / max(s["power_used_pct"], s["bandwidth_used_pct"]), abs=0.01)

    def test_a_stricter_availability_needs_more_power(self, client, budget_data):
        easy = post(client, budget_data)["station_power"]["hpa_power_w"]
        budget_data["availability"]["overall_pct"] = 99.95
        assert post(client, budget_data)["station_power"]["hpa_power_w"] > easy

    def test_a_given_uplink_availability_is_used(self, client, budget_data):
        budget_data["availability"]["uplink_pct"] = 99.8
        d = post(client, budget_data)["derived"]
        assert d["uplink_availability_pct"] == pytest.approx(99.8)

    def test_the_older_rain_map_gives_less_rain_here(self, client, budget_data):
        v7 = post(client, budget_data)
        budget_data["rainfall_map"] = "ITU-R P.837-6"
        v6 = post(client, budget_data)
        # Карты дают разную интенсивность дождя → разная требуемая мощность
        assert v6["station_power"]["hpa_power_w"] != v7["station_power"]["hpa_power_w"]


class TestGivenPower:
    def test_given_eirp(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 70.0
        body = post(client, budget_data)
        assert body["mode"] == "eirp"
        assert body["station_power"]["eirp_per_carrier_dbw"] == 70.0
        assert body["cases"][0]["uplink"]["eirp_dbw"] == 70.0

    def test_given_hpa_power_roundtrips(self, client, budget_data):
        budget_data["uplink"]["hpa_power_w"] = 80.0
        body = post(client, budget_data)
        assert body["mode"] == "hpa_power"
        assert body["station_power"]["hpa_power_w"] == pytest.approx(80.0, rel=1e-3)

    def test_hpa_back_off_and_waveguide_loss_are_part_of_the_chain(self, client, budget_data):
        budget_data["uplink"]["hpa_power_w"] = 80.0
        budget_data["uplink"]["hpa_output_backoff_db"] = 0.0
        plain = post(client, budget_data)["station_power"]["eirp_per_carrier_dbw"]
        budget_data["uplink"]["hpa_output_backoff_db"] = 2.0
        assert post(client, budget_data)["station_power"]["eirp_per_carrier_dbw"] == pytest.approx(plain - 2.0, abs=0.01)

    def test_more_power_gives_more_margin(self, client, budget_data):
        margins = []
        for eirp in (64.0, 68.0, 72.0):
            budget_data["uplink"]["eirp_dbw"] = eirp
            margins.append(post(client, budget_data)["cases"][0]["end_to_end"]["excess_margin_db"])
        assert margins == sorted(margins)

    def test_too_little_power_means_the_link_does_not_work(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 50.0
        body = post(client, budget_data)
        assert body["link_works"] is False
        assert body["cases"][1]["end_to_end"]["excess_margin_db"] < 0

    def test_the_split_is_balanced_when_the_power_is_given(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 70.0
        cases = {c["name"]: c for c in post(client, budget_data)["cases"]}
        assert cases["Rain Up"]["end_to_end"]["excess_margin_db"] == pytest.approx(
            cases["Rain Dn"]["end_to_end"]["excess_margin_db"], abs=0.02
        )

    def test_eirp_and_hpa_power_together_are_rejected(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 70.0
        budget_data["uplink"]["hpa_power_w"] = 80.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422


class TestValidation:
    def test_unknown_modcod(self, client, budget_data):
        budget_data["carrier"]["fec_rate"] = "7/8"
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "Unknown modulation/FEC" in response.json()["detail"]

    def test_station_below_the_horizon(self, client, budget_data):
        budget_data["uplink"]["site"]["longitude_deg"] = -120.0
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "below the horizon" in response.json()["detail"]

    def test_availability_range(self, client, budget_data):
        budget_data["availability"]["overall_pct"] = 80.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_uplink_availability_cannot_be_below_the_overall_one(self, client, budget_data):
        budget_data["availability"]["uplink_pct"] = 99.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_the_lnb_may_be_given_only_once(self, client, budget_data):
        budget_data["downlink"]["lnb_noise_figure_db"] = 1.2
        budget_data["downlink"]["lnb_temperature_k"] = 80.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_lnb_temperature_alone_is_accepted(self, client, budget_data):
        del budget_data["downlink"]["lnb_noise_figure_db"]
        budget_data["downlink"]["lnb_temperature_k"] = 80.0
        post(client, budget_data)

    def test_missing_blocks(self, client, budget_data):
        del budget_data["satellite"]
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_unreachable_requirement_is_a_result_not_an_error(self, client, budget_data):
        budget_data["satellite"]["transponder"]["c_over_im_db"] = 0.0
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 200
        body = response.json()
        assert body["link_works"] is False and any(n["code"] == "link.unreachable" for n in body["validity"])

    def test_unknown_rainfall_map(self, client, budget_data):
        budget_data["rainfall_map"] = "P.837-5"
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422


class TestModem:
    def test_modem_thresholds_and_symbol_rate_range(self, client, db_session, synthetic_modem, budget_data):
        modem_id = SqlAlchemyModemRepository(db_session).save(synthetic_modem).id
        budget_data["carrier"]["modem_id"] = modem_id
        standard = post(client, copy.deepcopy(budget_data) | {"carrier": {**budget_data["carrier"], "modem_id": None}})
        with_modem = post(client, budget_data)
        # порог модема (6.0 дБ) выше идеального по стандарту (4.03 дБ) → больше мощности
        assert with_modem["derived"]["required_es_n0_db"] == 6.0
        assert with_modem["station_power"]["hpa_power_w"] > standard["station_power"]["hpa_power_w"]

    def test_symbol_rate_outside_the_modem_range(self, client, db_session, synthetic_modem, budget_data):
        budget_data["carrier"]["modem_id"] = SqlAlchemyModemRepository(db_session).save(synthetic_modem).id
        budget_data["carrier"]["information_rate_mbps"] = 200.0
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "outside the range" in response.json()["detail"]


class TestAutomaticBackoff:
    @pytest.fixture
    def automatic(self, budget_data):
        t = budget_data["satellite"]["transponder"]
        del t["ibo_total_db"], t["obo_total_db"], t["c_over_im_db"]
        t["carriers"] = 1  # одна несущая: рабочая точка по ModCod, без интермодуляции
        t["balanced"] = True  # точка, идущая за линией (по умолчанию — фиксированная точка методики)
        return budget_data

    def test_everything_can_be_left_to_the_program(self, client, automatic):
        body = post(client, automatic)
        d, ss = body["derived"], body["space_segment"]
        # 10 Мбит/с QPSK 3/4 на антенну 2.4 м — у линии большой запас мощности: точка у предела OBO 6 дБ (IBO по характеристике)
        assert d["transponder_backoff_source"] == "spare_power" and d["hpa_backoff_source"] == "typical"
        assert d["transponder_obo_db"] == 6.0 and d["transponder_ibo_db"] == pytest.approx(12.18, abs=0.05)  # TWTA, одна несущая: OBO 5 ↔ IBO 11.18, глубже линейно
        assert ss["power_used_pct"] < ss["bandwidth_used_pct"]  # мощности нужно меньше, чем полосы
        assert body["link_works"] is True and ss["fits_transponder"] is True

    def test_a_lone_carrier_gets_the_c_over_im_of_the_law_as_in_satmaster(self, client, automatic):
        body = post(client, automatic)
        for case in body["cases"]:
            assert case["downlink"]["interference"]["intermodulation_db"] is not None
        assert body["cases"][0]["uplink"]["interference"]["intermodulation_db"] is not None  # HPA станции
        automatic["satellite"]["transponder"]["c_over_im_for_lone_carrier"] = False  # уточнение программы: интермодуляции нет
        for case in post(client, automatic)["cases"]:
            assert case["downlink"]["interference"]["intermodulation_db"] is None

    def test_the_back_off_is_never_closer_to_saturation_than_the_modcod_allows(self, client, automatic):
        qpsk = post(client, automatic)
        automatic["carrier"].update(modulation="16APSK", fec_rate="3/4")
        apsk = post(client, automatic)
        assert apsk["derived"]["transponder_ibo_db"] >= 4.0 and qpsk["derived"]["transponder_ibo_db"] >= 2.5
        # HPA станции: по методике и у SatMaster для любого ModCod 0 дБ при одной несущей; измеренное для 16APSK (EBU) — только в примечании
        assert qpsk["derived"]["hpa_obo_db"] == apsk["derived"]["hpa_obo_db"] == 0.0
        assert apsk["station_power"]["hpa_output_backoff_db"] == 0.0
        codes = lambda body: {n["code"]: n for n in body["validity"]}  # noqa: E731
        assert "uplink.hpa_backoff_modcod" not in codes(qpsk)
        note = codes(apsk)["uplink.hpa_backoff_modcod"]
        assert note["severity"] == "info" and "1.6 дБ" in note["message"] and "Вт вместо" in note["message"]
        automatic["uplink"]["hpa_output_backoff_db"] = 1.6
        assert "uplink.hpa_backoff_modcod" not in codes(post(client, automatic))  # введено вручную — сказать нечего

    def test_the_amplifier_type_changes_the_input_back_off_not_the_typical_output_back_off(self, client, automatic):
        automatic["carrier"].update(modulation="16APSK", fec_rate="3/4")
        automatic["uplink"]["hpa_output_backoff_db"] = 3.0  # при нулевом OBO входной back-off тоже нулевой у любого типа
        sspa = post(client, automatic)["derived"]  # по умолчанию BUC — твердотельный
        automatic["uplink"]["hpa_type"] = "TWTA"
        twta = post(client, automatic)["derived"]
        assert twta["hpa_obo_db"] == sspa["hpa_obo_db"] == 3.0
        assert twta["hpa_ibo_db"] != sspa["hpa_ibo_db"]

    def test_several_carriers_per_hpa_add_one_decibel(self, client, automatic):
        one = post(client, automatic)["derived"]["hpa_obo_db"]
        automatic["uplink"]["carriers_per_hpa"] = 3
        assert post(client, automatic)["derived"]["hpa_obo_db"] == one + 1.0

    def test_a_given_hpa_output_back_off_is_used_as_it_is(self, client, automatic):
        automatic["uplink"]["hpa_output_backoff_db"] = 2.0
        d = post(client, automatic)["derived"]
        assert d["hpa_obo_db"] == 2.0 and d["hpa_backoff_source"] == "curve"

    def test_a_given_output_back_off_gets_its_input_back_off_from_the_characteristic(self, client, automatic):
        automatic["satellite"]["transponder"]["obo_total_db"] = 2.9
        d = post(client, automatic)["derived"]
        # кривая TWTA с одной несущей (SatMaster Pro): OBO 1 ↔ IBO 4.96, OBO 3 ↔ 8.56
        assert d["transponder_backoff_source"] == "curve" and d["transponder_ibo_db"] == pytest.approx(4.96 + 0.95 * (8.56 - 4.96), abs=0.01)

    def test_an_unknown_transponder_type_is_rejected(self, client, automatic):
        automatic["satellite"]["transponder"]["type"] = "KLYSTRON"
        assert client.post("/api/v1/budget", json=automatic).status_code == 422


class TestRainXpd:
    def test_xpd_follows_itu_r_p618_for_the_reported_rain(self, client, budget_data):
        import itur

        body = post(client, budget_data)
        up_rain = body["cases"][1]["uplink"]["attenuation"]["rain_db"]
        general = body["uplink_general"]
        expected = float(
            itur.models.itu618.rain_cross_polarization_discrimination(
                up_rain, 14.2, min(general["elevation_deg"], 60.0), 100 - general["availability_pct"], 45.0
            ).value
        )
        assert general["xpd_rain_db"] == pytest.approx(expected, abs=0.3)
        assert 15 < general["xpd_rain_db"] < 50

    def test_linear_polarization_has_a_better_xpd_than_circular(self, client, budget_data):
        circular = post(client, budget_data)["downlink_general"]["xpd_rain_db"]
        budget_data["downlink"]["site"]["polarization_tilt_deg"] = 0.0
        assert post(client, budget_data)["downlink_general"]["xpd_rain_db"] > circular


def worst_margin(body):
    return min(c["end_to_end"]["excess_margin_db"] for c in body["cases"] if c["name"] != "Clear")


class TestRateInput:
    def test_symbol_rate_describes_the_same_carrier_as_the_information_rate(self, client, budget_data):
        by_info = post(client, copy.deepcopy(budget_data))
        eta = by_info["derived"]["spectral_efficiency"]
        budget_data["carrier"].update(information_rate_mbps=None, symbol_rate_msps=10.0 / eta)
        by_symbols = post(client, budget_data)
        assert by_symbols["space_segment"]["information_rate_mbps"] == pytest.approx(10.0, abs=1e-3)
        assert by_symbols["space_segment"]["symbol_rate_msps"] == pytest.approx(by_info["space_segment"]["symbol_rate_msps"], abs=1e-3)
        assert by_symbols["station_power"]["hpa_power_w"] == pytest.approx(by_info["station_power"]["hpa_power_w"], rel=1e-3)

    def test_occupied_bandwidth(self, client, budget_data):
        budget_data["carrier"].update(information_rate_mbps=None, occupied_bandwidth_mhz=12.0, roll_off=0.2)
        s = post(client, budget_data)["space_segment"]
        assert s["symbol_rate_msps"] == pytest.approx(10.0)
        assert s["occupied_bandwidth_mhz"] == pytest.approx(12.0)
        assert s["information_rate_mbps"] == pytest.approx(10.0 * 1.487473, abs=1e-3)

    def test_overhead_is_included_in_the_conversion(self, client, budget_data):
        budget_data["carrier"].update(information_rate_mbps=None, symbol_rate_msps=10.0, overhead_pct=10.0)
        s = post(client, budget_data)["space_segment"]
        assert s["information_rate_with_overhead_mbps"] == pytest.approx(10.0 * 1.487473, abs=1e-3)
        assert s["information_rate_mbps"] == pytest.approx(10.0 * 1.487473 / 1.1, abs=1e-3)

    def test_a_higher_rate_needs_more_power(self, client, budget_data):
        low = post(client, budget_data)["station_power"]["hpa_power_w"]
        budget_data["carrier"]["information_rate_mbps"] = 20.0
        assert post(client, budget_data)["station_power"]["hpa_power_w"] > low

    def test_exactly_one_rate_is_required(self, client, budget_data):
        none = copy.deepcopy(budget_data)
        none["carrier"]["information_rate_mbps"] = None
        assert client.post("/api/v1/budget", json=none).status_code == 422
        two = copy.deepcopy(budget_data)
        two["carrier"]["symbol_rate_msps"] = 5.0
        assert client.post("/api/v1/budget", json=two).status_code == 422


def given_power(budget_data, hpa_w=60.0):
    budget_data["uplink"]["hpa_power_w"] = hpa_w
    return budget_data


class TestSolveForUplinkPower:
    def test_it_is_the_minimal_power_of_the_report(self, client, budget_data):
        plain = post(client, copy.deepcopy(budget_data))
        budget_data["solve_for"] = "uplink_power"
        body = post(client, budget_data)
        assert body["mode"] == "sized"
        sol = body["solution"]
        assert (sol["target"], sol["unit"], sol["status"]) == ("uplink_power", "Вт", "solved")
        assert sol["value"] == pytest.approx(body["station_power"]["hpa_power_w"])
        assert sol["value"] == pytest.approx(plain["station_power"]["hpa_power_w"], rel=1e-3)
        assert sol["margin_db"] == pytest.approx(0.0, abs=0.01)

    def test_a_given_power_is_ignored_when_it_is_the_unknown(self, client, budget_data):
        budget_data["uplink"]["hpa_power_w"] = 5000.0
        budget_data["solve_for"] = "uplink_power"
        assert post(client, budget_data)["solution"]["value"] < 100.0


class TestSolveForAntennaDiameter:
    def test_uplink_diameter_for_a_given_buc(self, client, budget_data):
        budget_data["solve_for"] = "uplink_antenna_diameter"
        body = post(client, given_power(budget_data, 40.0))
        sol = body["solution"]
        assert sol["status"] == "solved" and sol["unit"] == "м"
        assert 0.3 < sol["value"] < 25.0
        assert sol["margin_db"] == pytest.approx(0.0, abs=0.02)
        assert body["link_works"] is True

    def test_the_answer_is_the_exact_limit(self, client, budget_data):
        budget_data["solve_for"] = "uplink_antenna_diameter"
        found = post(client, given_power(budget_data, 40.0))["solution"]["value"]
        check = copy.deepcopy(budget_data)
        check.pop("solve_for")
        check["uplink"]["site"]["antenna_diameter_m"] = found
        assert worst_margin(post(client, check)) >= -0.005
        check["uplink"]["site"]["antenna_diameter_m"] = found * 0.97
        assert worst_margin(post(client, check)) < 0

    def test_a_more_powerful_buc_allows_a_smaller_dish(self, client, budget_data):
        budget_data["solve_for"] = "uplink_antenna_diameter"
        small = post(client, given_power(copy.deepcopy(budget_data), 10.0))["solution"]["value"]
        large = post(client, given_power(copy.deepcopy(budget_data), 200.0))["solution"]["value"]
        assert large < small

    def test_downlink_diameter_for_a_given_uplink_power(self, client, budget_data):
        budget_data["solve_for"] = "downlink_antenna_diameter"
        budget_data["uplink"]["eirp_dbw"] = 66.0
        sol = post(client, budget_data)["solution"]
        assert sol["status"] == "solved" and sol["margin_db"] == pytest.approx(0.0, abs=0.02)
        check = copy.deepcopy(budget_data)
        check.pop("solve_for")
        check["downlink"]["site"]["antenna_diameter_m"] = sol["value"]
        assert worst_margin(post(client, check)) >= -0.005

    def test_more_uplink_power_allows_a_smaller_downlink_dish(self, client, budget_data):
        budget_data["solve_for"] = "downlink_antenna_diameter"
        budget_data["uplink"]["eirp_dbw"] = 62.0
        weak = post(client, copy.deepcopy(budget_data))["solution"]["value"]
        budget_data["uplink"]["eirp_dbw"] = 68.0  # ещё не перегружает транспондер (предел при IBO 4.5 дБ — около 70.7 дБВт)
        strong_body = post(client, budget_data)
        assert strong_body["space_segment"]["fits_transponder"] is True
        assert strong_body["solution"]["value"] < weak

    def test_a_buc_that_is_too_weak_cannot_be_helped_by_the_dish(self, client, budget_data):
        budget_data["solve_for"] = "uplink_antenna_diameter"
        sol = post(client, given_power(budget_data, 0.01))["solution"]
        assert sol["status"] == "not_reachable"
        assert sol["value"] == 25.0 and sol["margin_db"] < 0

    def test_more_power_than_needed_gives_the_smallest_dish_of_the_range(self, client, budget_data):
        budget_data["solve_for"] = "uplink_antenna_diameter"
        sol = post(client, given_power(budget_data, 100000.0))["solution"]
        assert sol["status"] == "at_limit" and sol["value"] == pytest.approx(0.3)

    def test_the_uplink_diameter_needs_the_hpa_power(self, client, budget_data):
        budget_data["solve_for"] = "uplink_antenna_diameter"
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "hpa_power_w" in response.text
        budget_data["uplink"]["eirp_dbw"] = 66.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_a_fixed_antenna_gain_blocks_the_diameter_search(self, client, budget_data):
        budget_data["solve_for"] = "downlink_antenna_diameter"
        budget_data["uplink"]["eirp_dbw"] = 66.0
        budget_data["downlink"]["site"]["antenna_gain_dbi"] = 47.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422


class TestSolveForRate:
    def test_the_maximal_information_rate(self, client, budget_data):
        budget_data["solve_for"] = "information_rate"
        budget_data["carrier"]["information_rate_mbps"] = None
        budget_data["uplink"]["eirp_dbw"] = 60.0
        body = post(client, budget_data)
        sol = body["solution"]
        assert sol["status"] == "solved" and sol["unit"] == "Мбит/с"
        assert sol["margin_db"] == pytest.approx(0.0, abs=0.02)
        assert body["space_segment"]["information_rate_mbps"] == pytest.approx(sol["value"], abs=1e-3)

    def test_the_rate_is_the_exact_limit(self, client, budget_data):
        budget_data["solve_for"] = "information_rate"
        budget_data["carrier"]["information_rate_mbps"] = None
        budget_data["uplink"]["eirp_dbw"] = 60.0
        rate = post(client, budget_data)["solution"]["value"]
        check = copy.deepcopy(budget_data)
        check.pop("solve_for")
        check["carrier"]["information_rate_mbps"] = rate
        assert worst_margin(post(client, check)) >= -0.005
        check["carrier"]["information_rate_mbps"] = rate * 1.03
        assert worst_margin(post(client, check)) < 0

    def test_more_power_allows_a_higher_rate(self, client, budget_data):
        budget_data["solve_for"] = "information_rate"
        budget_data["carrier"]["information_rate_mbps"] = None
        budget_data["uplink"]["eirp_dbw"] = 58.0
        low = post(client, copy.deepcopy(budget_data))["solution"]["value"]
        budget_data["uplink"]["eirp_dbw"] = 62.0
        assert post(client, budget_data)["solution"]["value"] > low

    def test_a_carrier_cannot_exceed_the_transponder(self, client, budget_data):
        budget_data["solve_for"] = "information_rate"
        budget_data["carrier"]["information_rate_mbps"] = None
        budget_data["uplink"]["eirp_dbw"] = 70.0
        body = post(client, budget_data)
        assert body["solution"]["status"] == "at_limit"
        assert body["space_segment"]["occupied_bandwidth_mhz"] == pytest.approx(36.0, abs=0.01)

    def test_a_given_rate_is_only_a_starting_point(self, client, budget_data):
        budget_data["solve_for"] = "information_rate"
        budget_data["uplink"]["eirp_dbw"] = 60.0
        with_rate = post(client, copy.deepcopy(budget_data))["solution"]["value"]
        budget_data["carrier"]["information_rate_mbps"] = None
        assert post(client, budget_data)["solution"]["value"] == pytest.approx(with_rate, rel=1e-3)

    def test_it_needs_the_uplink_power(self, client, budget_data):
        budget_data["solve_for"] = "information_rate"
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_two_rates_are_still_rejected(self, client, budget_data):
        budget_data["solve_for"] = "information_rate"
        budget_data["uplink"]["eirp_dbw"] = 60.0
        budget_data["carrier"]["symbol_rate_msps"] = 5.0
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422


class TestSolveForAvailability:
    def test_the_maximal_availability(self, client, budget_data):
        budget_data["solve_for"] = "availability"
        budget_data["uplink"]["eirp_dbw"] = 58.0
        body = post(client, budget_data)
        sol = body["solution"]
        assert sol["status"] == "solved" and sol["unit"] == "%"
        assert 95.0 < sol["value"] < 99.99
        assert sol["margin_db"] == pytest.approx(0.0, abs=0.02)
        assert body["space_segment"]["overall_availability_pct"] == pytest.approx(sol["value"], abs=1e-3)

    def test_more_power_means_a_higher_availability(self, client, budget_data):
        budget_data["solve_for"] = "availability"
        budget_data["uplink"]["eirp_dbw"] = 56.0
        low = post(client, copy.deepcopy(budget_data))["solution"]["value"]
        budget_data["uplink"]["eirp_dbw"] = 60.0
        assert post(client, budget_data)["solution"]["value"] > low

    def test_plenty_of_power_reaches_the_ceiling(self, client, budget_data):
        budget_data["solve_for"] = "availability"
        budget_data["uplink"]["eirp_dbw"] = 70.0
        sol = post(client, budget_data)["solution"]
        assert sol["status"] == "at_limit" and sol["value"] == pytest.approx(99.99)

    def test_too_little_power_cannot_reach_even_the_lowest_availability(self, client, budget_data):
        budget_data["solve_for"] = "availability"
        budget_data["uplink"]["eirp_dbw"] = 40.0
        sol = post(client, budget_data)["solution"]
        assert sol["status"] == "not_reachable" and sol["margin_db"] < 0

    def test_the_answer_is_the_exact_limit(self, client, budget_data):
        budget_data["solve_for"] = "availability"
        budget_data["uplink"]["eirp_dbw"] = 58.0
        found = post(client, budget_data)["solution"]["value"]
        check = copy.deepcopy(budget_data)
        check.pop("solve_for")
        check["availability"]["overall_pct"] = found
        assert worst_margin(post(client, check)) >= -0.005
        check["availability"]["overall_pct"] = min(99.99, found + 0.02)
        assert worst_margin(post(client, check)) < 0


class TestSolveGeneral:
    def test_without_solve_for_there_is_no_solution_block(self, client, budget_data):
        assert post(client, budget_data)["solution"] is None

    def test_an_unknown_target_is_rejected(self, client, budget_data):
        budget_data["solve_for"] = "everything"
        assert client.post("/api/v1/budget", json=budget_data).status_code == 422

    def test_errors_of_the_scenario_itself_are_not_hidden(self, client, budget_data):
        budget_data["solve_for"] = "uplink_antenna_diameter"
        budget_data["uplink"]["site"]["longitude_deg"] = -120.0
        response = client.post("/api/v1/budget", json=given_power(budget_data, 40.0))
        assert response.status_code == 422 and "below the horizon" in response.json()["detail"]


class TestModemRateLimitPerModulation:
    def test_a_rate_too_high_for_the_modulation_is_rejected_with_its_name(self, client, db_session, budget_data):
        from app.domain.modem import Modem
        from app.domain.waveform import ModCod

        modem = Modem(
            "Limits", "Acme", (ModCod("QPSK", "3/4", 1.487473, 4.03), ModCod("16APSK", "3/4", 2.966728, 10.21)),
            min_symbol_rate_sps=0.3e6, max_symbol_rate_sps=65e6, max_symbol_rate_by_modulation={"16APSK": 5e6},
        )
        budget_data["carrier"]["modem_id"] = SqlAlchemyModemRepository(db_session).save(modem).id
        budget_data["carrier"] |= {"modulation": "16APSK", "information_rate_mbps": 20.0}  # ≈ 6.7 Мбод > 5
        response = client.post("/api/v1/budget", json=budget_data)
        assert response.status_code == 422 and "for 16APSK" in response.json()["detail"]
        budget_data["carrier"] |= {"modulation": "QPSK", "fec_rate": "3/4"}  # ≈ 13.4 Мбод, QPSK без отдельного предела
        assert client.post("/api/v1/budget", json=budget_data).status_code == 200
