"""A carrier must fit into the transponder: its bandwidth and its power may not exceed what the transponder has."""
import copy

import pytest
from fastapi.testclient import TestClient

from app.calculations.transmitter import calculate_ibo_from_obo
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


@pytest.fixture
def automatic(budget_data):
    for key in ("ibo_total_db", "obo_total_db", "c_over_im_db"):
        budget_data["satellite"]["transponder"].pop(key)
    budget_data["satellite"]["transponder"]["balanced"] = True  # these tests are about the point that follows the link (not the default)
    return budget_data


class TestBandwidth:
    def test_a_carrier_wider_than_the_transponder_is_impossible(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 60.0  # QPSK 3/4: ≈ 48 МГц выделено в транспондере 36 МГц
        body = post(client, automatic)
        ss = body["space_segment"]
        assert ss["bandwidth_used_pct"] > 100.0
        assert ss["fits_transponder"] is False and body["link_works"] is False

    def test_the_link_has_a_margin_but_it_does_not_help(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 60.0
        body = post(client, automatic)
        for case in body["cases"]:
            if case["name"] != "Clear":
                assert case["end_to_end"]["excess_margin_db"] >= -0.02  # мощности хватает, не хватает полосы
        assert body["link_works"] is False

    def test_a_carrier_that_fits_works(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 30.0
        body = post(client, automatic)
        assert body["space_segment"]["bandwidth_used_pct"] < 100.0
        assert body["space_segment"]["fits_transponder"] is True and body["link_works"] is True

    def test_a_given_power_does_not_change_it(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 60.0
        automatic["uplink"]["hpa_power_w"] = 500.0
        assert post(client, automatic)["link_works"] is False

    def test_the_maximal_rate_never_exceeds_the_transponder(self, client, automatic):
        automatic["solve_for"] = "information_rate"
        automatic["carrier"]["information_rate_mbps"] = None
        automatic["uplink"]["eirp_dbw"] = 70.0
        body = post(client, automatic)
        assert body["space_segment"]["bandwidth_used_pct"] <= 100.01
        assert body["space_segment"]["occupied_bandwidth_mhz"] <= 36.0 + 0.01


class TestPower:
    """With a fixed operating point the carrier cannot take more than the share of the power that is left to it."""

    def test_more_uplink_power_than_the_operating_point_allows_over_drives_the_transponder(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 72.0  # предел при IBO 4.5 дБ — около 70.7 дБВт
        body = post(client, budget_data)
        ss = body["space_segment"]
        assert ss["power_used_pct"] > 100.0
        # PEB больше полосы транспондера — энергетики транспондера не хватает
        assert ss["power_equivalent_bandwidth_mhz"] > 36.0
        assert ss["fits_transponder"] is False and body["link_works"] is False

    def test_a_lower_power_is_fine(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 66.0
        body = post(client, budget_data)
        assert body["space_segment"]["power_used_pct"] < 100.0
        assert body["space_segment"]["fits_transponder"] is True and body["link_works"] is True

    def test_the_boundary_is_the_whole_power(self, client, budget_data):
        budget_data["uplink"]["eirp_dbw"] = 70.0
        assert post(client, budget_data)["space_segment"]["fits_transponder"] is True
        budget_data["uplink"]["eirp_dbw"] = 71.0
        assert post(client, budget_data)["space_segment"]["fits_transponder"] is False


class TestLoneCarrier:
    """A carrier alone in the transponder has all its power: the operating point follows the carrier."""

    @pytest.fixture
    def demanding(self, automatic):
        # слабая приёмная антенна: линии нужна вся мощность, которую транспондер может дать в рабочей точке
        automatic["satellite"]["transponder"]["carriers"] = 1
        automatic["downlink"]["site"]["antenna_diameter_m"] = 0.6
        automatic["carrier"]["information_rate_mbps"] = 30.0
        return automatic

    def test_the_equivalent_bandwidth_is_the_whole_transponder(self, client, demanding):
        body = post(client, demanding)
        ss = body["space_segment"]
        assert body["derived"]["transponder_backoff_source"] == "balanced"
        assert ss["power_used_pct"] == pytest.approx(100.0, abs=0.01)
        assert ss["power_equivalent_bandwidth_mhz"] == pytest.approx(36.0, abs=0.01)

    def test_a_lone_carrier_is_balanced_deeper_than_the_typical_shared_point(self, client, automatic):
        # Не всегда OBO 3 дБ и не всегда 1 дБ: линия, которой нужно немного меньше мощности, чем даёт насыщение,
        # получает точку по своей потребности (здесь около IBO 6 / OBO 4.3) и PEB, равный полосе транспондера
        automatic["satellite"]["transponder"]["carriers"] = 1
        automatic["downlink"]["site"]["antenna_diameter_m"] = 0.75
        automatic["carrier"]["information_rate_mbps"] = 30.0
        body = post(client, automatic)
        d = body["derived"]
        assert d["transponder_backoff_source"] == "balanced"
        assert 3.0 < d["transponder_obo_db"] < 6.0 and 7.0 < d["transponder_ibo_db"] < 11.5
        assert body["space_segment"]["power_equivalent_bandwidth_mhz"] == pytest.approx(36.0, abs=0.01)

    def test_a_link_with_power_to_spare_leaves_it_in_the_transponder(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 1
        body = post(client, automatic)
        assert body["derived"]["transponder_backoff_source"] == "spare_power"
        assert body["derived"]["transponder_obo_db"] == 6.0  # не глубже предела планирования
        assert body["space_segment"]["power_used_pct"] < 100.0 and body["link_works"] is True

    def test_the_operating_point_follows_the_uplink_power(self, client, demanding):
        points = {}
        for eirp in (71.0, 72.0):  # между пределом OBO 6 дБ (≈67.5 дБВт) и точкой ModCod (≈72.7 дБВт)
            demanding["uplink"]["eirp_dbw"] = eirp
            d = post(client, demanding)["derived"]
            points[eirp] = d["transponder_ibo_db"]
            assert d["transponder_backoff_source"] == "balanced"
        assert points[71.0] - points[72.0] == pytest.approx(1.0, abs=0.01)  # на 1 дБ больше EIRP — на 1 дБ ближе к насыщению

    def test_the_link_is_closed_by_the_operating_point_not_by_a_fixed_one(self, client, demanding):
        # Один и тот же результат при подборе мощности и при заданной найденной мощности
        sized = post(client, demanding)
        checked = copy.deepcopy(demanding)
        checked["uplink"]["hpa_power_w"] = sized["station_power"]["hpa_power_w"]
        again = post(client, checked)
        assert again["derived"]["transponder_ibo_db"] == pytest.approx(sized["derived"]["transponder_ibo_db"], abs=0.02)
        assert min(c["end_to_end"]["excess_margin_db"] for c in again["cases"][1:]) == pytest.approx(0.0, abs=0.03)

    def test_it_is_not_driven_closer_to_saturation_than_the_modcod_allows(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 1
        automatic["carrier"] |= {"modulation": "16APSK", "fec_rate": "3/4"}
        automatic["uplink"]["eirp_dbw"] = 74.0  # IBO несущей около 1 дБ, а 16APSK требует не меньше 4 дБ
        body = post(client, automatic)
        assert body["derived"]["transponder_ibo_db"] == pytest.approx(4.0)
        assert body["derived"]["transponder_backoff_source"] == "power_limited"
        assert body["space_segment"]["power_used_pct"] > 100.0 and body["link_works"] is False

    def test_a_link_that_needs_more_power_than_the_transponder_has_is_impossible(self, client, automatic):
        # слабая приёмная антенна: чтобы закрыть downlink, нужно больше мощности, чем способен дать транспондер
        automatic["satellite"]["transponder"]["carriers"] = 1
        automatic["downlink"]["site"]["antenna_diameter_m"] = 0.6
        automatic["carrier"] |= {"modulation": "16APSK", "fec_rate": "3/4", "information_rate_mbps": 40.0}
        body = post(client, automatic)
        # подбор мощности останавливается на потолке транспондера (несущая занимает 100 % его мощности), запас отрицателен
        assert body["space_segment"]["power_used_pct"] == pytest.approx(100.0, abs=0.05)
        assert body["link_works"] is False
        assert min(c["end_to_end"]["excess_margin_db"] for c in body["cases"][1:]) < 0


class TestSharedCarrier:
    """A carrier that shares the transponder: its share of the power follows its share of the bandwidth."""

    @pytest.fixture
    def demanding(self, automatic):
        automatic["downlink"]["site"]["antenna_diameter_m"] = 1.2
        automatic["carrier"] |= {"modulation": "8PSK", "fec_rate": "3/4"}
        return automatic

    def test_the_share_of_the_power_equals_the_share_of_the_bandwidth(self, client, demanding):
        # С C/IM транспондера по SatMaster (TWTA, 4 несущих: 14.5 дБ при OBO 3 дБ) антенна 1.2 м уже уводит точку на предел
        # ModCod; баланс долей — у антенны, которой не нужна лишняя мощность
        demanding["downlink"]["site"]["antenna_diameter_m"] = 2.4
        body = post(client, demanding)
        ss = body["space_segment"]
        assert body["derived"]["transponder_backoff_source"] == "balanced"
        assert ss["power_used_pct"] == pytest.approx(ss["bandwidth_used_pct"], abs=0.05)
        assert ss["power_equivalent_bandwidth_mhz"] == pytest.approx(ss["allocated_bandwidth_mhz"], abs=0.02)

    def test_the_operating_point_does_not_depend_on_the_rate(self, client, demanding):
        # В сбалансированной линии важна спектральная плотность мощности, а не ширина несущей (при одном числе несущих:
        # от него зависит связь IBO ↔ OBO). Антенна 1.2 м уже упирается в нижнюю границу — точку методики, она от скорости не зависит
        demanding["satellite"]["transponder"]["carriers"] = 4
        demanding["downlink"]["site"]["antenna_diameter_m"] = 1.8
        ibo = {}
        for rate in (10.0, 20.0, 40.0):
            demanding["carrier"]["information_rate_mbps"] = rate
            body = post(client, demanding)
            assert body["derived"]["transponder_backoff_source"] == "balanced"
            ibo[rate] = body["derived"]["transponder_ibo_db"]
        assert max(ibo.values()) - min(ibo.values()) < 0.05

    def test_a_heavy_link_stops_at_the_methodology_point_whatever_the_rate(self, client, demanding):
        demanding["satellite"]["transponder"]["carriers"] = 4
        for rate in (10.0, 20.0, 40.0):
            demanding["carrier"]["information_rate_mbps"] = rate
            derived = post(client, demanding)["derived"]
            assert derived["transponder_backoff_source"] == "power_limited"
            assert derived["transponder_ibo_db"] == pytest.approx(calculate_ibo_from_obo(3.0, "TWTA", 4), abs=0.01)

    def test_a_weaker_downlink_antenna_moves_the_point_closer_to_saturation(self, client, automatic):
        # QPSK 3/4: большая антенна — запас мощности (предел OBO 6 дБ), меньшая — баланс, ещё меньше — глубже в насыщение
        points = []
        for dish in (2.4, 1.2, 0.75):
            automatic["downlink"]["site"]["antenna_diameter_m"] = dish
            body = post(client, automatic)
            points.append((body["derived"]["transponder_obo_db"], body["derived"]["transponder_backoff_source"]))
        obos = [p[0] for p in points]
        assert obos == sorted(obos, reverse=True) and obos[0] > obos[-1]
        # слабая антенна упирается в предел ModCod (power_limited): мощности несущей больше её доли полосы
        assert points[0][1] == "spare_power" and points[-1][1] in ("balanced", "power_limited")

    def test_the_intermodulation_gets_worse_when_the_point_moves_closer_to_saturation(self, client, demanding):
        demanding["downlink"]["site"]["antenna_diameter_m"] = 2.4
        far = post(client, demanding)["cases"][0]["downlink"]["interference"]["intermodulation_db"]
        demanding["downlink"]["site"]["antenna_diameter_m"] = 1.2
        near = post(client, demanding)["cases"][0]["downlink"]["interference"]["intermodulation_db"]
        assert near < far

    def test_the_fixed_point_of_the_methodology_is_available(self, client, demanding):
        demanding["satellite"]["transponder"]["balanced"] = False
        body = post(client, demanding)
        d = body["derived"]
        # OBO 3 дБ вводится, IBO — по характеристике усилителя (как AUTO-IBO у SatMaster): несколько несущих, TWTA 6.29 дБ
        assert (d["transponder_obo_db"], d["transponder_backoff_source"]) == (3.0, "typical")
        assert d["transponder_ibo_db"] == pytest.approx(6.29, abs=0.01)
        # у этой линии мощности нужно больше доли полосы: при фиксированной точке получается перегруз
        assert body["space_segment"]["power_used_pct"] > body["space_segment"]["bandwidth_used_pct"]


class TestContinuityOfTheOperatingPoint:
    """The solver bisects on the EIRP: the margin must grow with it and the point must have no jumps."""

    @pytest.mark.parametrize("carriers", [1, 3])
    def test_the_margin_grows_with_the_eirp_and_the_point_has_no_jumps(self, client, automatic, carriers):
        automatic["satellite"]["transponder"]["carriers"] = carriers
        automatic["downlink"]["site"]["antenna_diameter_m"] = 1.2
        automatic["carrier"] |= {"modulation": "8PSK", "fec_rate": "3/4"}
        margins, obos, ibos = [], [], []
        for step in range(0, 26):
            automatic["uplink"]["eirp_dbw"] = 60.0 + 0.5 * step
            body = post(client, automatic)
            margins.append(min(c["end_to_end"]["excess_margin_db"] for c in body["cases"][1:]))
            obos.append(body["derived"]["transponder_obo_db"])
            ibos.append(body["derived"]["transponder_ibo_db"])
        # запас растёт вместе с EIRP. У транспондера с несколькими несущими, пока рабочая точка следует за линией, интермодуляция
        # (закон SatMaster: 2.8–3.2 дБ C/IM на дБ OBO) растёт быстрее несущей, и на узком участке перед пределом ModCod запас
        # чуть проседает (сотые доли дБ). У одной несущей её собственное C/IM (закон SatMaster) у насыщения падает быстрее, чем
        # растёт несущая: запас растёт до наилучшего back-off и дальше плавно спадает — без скачков
        steps = list(zip(margins, margins[1:], strict=False))
        if carriers == 1:
            peak = margins.index(max(margins))
            assert 0 < peak < len(margins) - 1
            assert all(after >= before - 1e-6 for before, after in steps[:peak])
            assert all(abs(after - before) < 0.5 for before, after in steps)
        else:
            for before, after in steps:
                assert after >= before - 0.05
        # ни IBO, ни OBO не прыгают: за шаг 0.5 дБ они меняются не больше, чем на 0.5 дБ, и не растут
        for before, after in zip(obos, obos[1:], strict=False):
            assert -0.5 - 1e-6 <= after - before <= 1e-6
        for before, after in zip(ibos, ibos[1:], strict=False):
            assert -0.5 - 1e-6 <= after - before <= 1e-6


class TestCompressionOfThePlannedPoint:
    """IBO − OBO of the planned point (the compression) moves the power of the station almost one to one."""

    def test_a_larger_input_back_off_at_the_same_output_back_off_lowers_the_station_power(self, client, automatic):
        import math

        automatic["downlink"]["site"]["antenna_diameter_m"] = 0.9
        automatic["satellite"]["transponder"] |= {"carriers": 1}
        watts = {}
        for ibo in (5.0, 6.6):  # IBO 5 вводят «по привычке»; по кривой одной несущей OBO 3 дБ отвечает IBO 6.6 дБ
            automatic["satellite"]["transponder"] |= {"ibo_total_db": ibo, "obo_total_db": 3.0}
            watts[ibo] = post(client, automatic)["station_power"]["hpa_power_w"]
        gain_db = 10 * math.log10(watts[5.0] / watts[6.6])
        assert 1.0 < gain_db < 1.7  # разность IBO на 1.6 дБ почти полностью переходит в мощность BUC

    def test_the_automatic_input_back_off_of_the_fixed_point_follows_the_characteristic(self, client, automatic):
        automatic["satellite"]["transponder"] |= {"carriers": 4, "balanced": False}
        twta = post(client, automatic)["derived"]["transponder_ibo_db"]
        automatic["satellite"]["transponder"]["type"] = "LTWTA"
        ltwta = post(client, automatic)["derived"]["transponder_ibo_db"]
        automatic["satellite"]["transponder"]["type"] = "SSPA"
        sspa = post(client, automatic)["derived"]["transponder_ibo_db"]
        assert ltwta < twta and sspa < twta  # линеаризованный и твердотельный усилители сжимают меньше


class TestTheTransponderCapsTheSizedPower:
    """Like SatMaster: the search for the minimal power stops where the carrier takes all the transponder power."""

    def test_the_sizing_stops_at_the_limit_with_a_negative_margin(self, client, automatic):
        automatic["satellite"]["transponder"]["carriers"] = 1
        automatic["downlink"]["site"]["antenna_diameter_m"] = 0.6
        automatic["carrier"] |= {"modulation": "16APSK", "fec_rate": "3/4", "information_rate_mbps": 40.0}
        capped = post(client, automatic)
        assert capped["space_segment"]["power_used_pct"] == pytest.approx(100.0, abs=0.05)
        assert capped["link_works"] is False
        # более мощная несущая только перегрузит транспондер
        automatic["uplink"]["hpa_power_w"] = capped["station_power"]["hpa_power_w"] * 3
        assert post(client, automatic)["space_segment"]["power_used_pct"] > 100.0

    def test_a_link_that_closes_is_not_touched(self, client, automatic):
        automatic["carrier"]["information_rate_mbps"] = 10.0
        body = post(client, automatic)
        assert body["link_works"] is True and body["space_segment"]["power_used_pct"] < 100.0
