"""The network calculation, point-to-point: two stations, one carrier per direction in a shared transponder."""
import copy

import pytest
from fastapi.testclient import TestClient

from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.application.calculate_network import CalculateNetwork
from app.calculations.multi_carrier import c_over_im_at_ibo_db
from app.calculations.transmitter import calculate_ibo_from_obo
from app.domain.propagation import ItuPropagationModel
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog
from app.infrastructure.db.session import get_session
from app.main import app
from app.schemas.budget import BudgetRequest
from app.schemas.network import NetworkRequest

TRANSPONDER_MHZ = 36.0
TRANSPONDER = {"sfd_reference_dbw_m2": -85.0, "g_over_t_uplink_db_k": 2.5, "eirp_saturation_dbw": 49.0, "bandwidth_mhz": TRANSPONDER_MHZ}


def carrier(rate=None, modcod=None, **extra):
    data = {"standard": "DVB-S2", **extra}
    if rate is not None:
        data["information_rate_mbps"] = rate
    if modcod is not None:
        data.update(modulation=modcod[0], fec_rate=modcod[1])
    return data


def network_data(rate_ab=4.0, rate_ba=2.0, modcod_ab=None, modcod_ba=None, **transponder):
    """A 1.2 m station and a 0.9 m station at Ku-band; the carriers of the two directions share one transponder."""
    return {
        "topology": "point_to_point",
        "task": "rates_given",
        "satellite": {"longitude_deg": 42.0, "transponder": {**TRANSPONDER, **transponder}},
        "stations": [
            {"name": "A", "latitude_deg": 5.0, "longitude_deg": 35.0, "antenna_diameter_m": 1.2, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5},
            {"name": "B", "latitude_deg": 6.0, "longitude_deg": 37.0, "antenna_diameter_m": 0.9, "tx_frequency_ghz": 14.2, "rx_frequency_ghz": 11.5},
        ],
        "links": [
            {"source": "A", "destination": "B", "carrier": carrier(rate_ab, modcod_ab)},
            {"source": "B", "destination": "A", "carrier": carrier(rate_ba, modcod_ba)},
        ],
        "availability": {"overall_pct": 99.5},
    }


@pytest.fixture(scope="module")
def use_case():
    return CalculateCarrierBudget(ItuPropagationModel, Dvbs2Catalog(), extended_catalog=Dvbs2xCatalog())


@pytest.fixture(scope="module")
def network(use_case):
    return CalculateNetwork(use_case)


def calculate(network, data):
    return network.execute(NetworkRequest.model_validate(data))


@pytest.fixture(scope="module")
def auto(network):
    """ModCod AUTO, rates given: the program balances bandwidth and power."""
    return calculate(network, network_data())


# the rates at which two fixed ModCods fill the transponder (found by the task fill_transponder, weights 2:1: both resources near 100 %)
FILL = dict(rate_ab=32.839, rate_ba=16.419, modcod_ab=("QPSK", "4/5"), modcod_ba=("8PSK", "3/5"))


@pytest.fixture(scope="module")
def filled(network):
    return calculate(network, network_data(**FILL))


class TestTheSummaryTable:
    def test_one_row_per_direction_with_antennas_through_an_arrow(self, auto):
        assert [r.direction for r in auto.rows] == ["A → B", "B → A"]
        assert [r.antennas_m for r in auto.rows] == ["1.2 → 0.9", "0.9 → 1.2"]
        assert [r.information_rate_mbps for r in auto.rows] == [4.0, 2.0]
        assert all(r.overall_availability_pct == 99.5 for r in auto.rows)

    def test_every_row_carries_the_fields_of_the_report(self, auto):
        for row in auto.rows:
            assert row.hpa_power_w > 0 and row.allocated_bandwidth_mhz > 0 and row.peb_mhz > 0
            assert row.effective_sfd_dbw_m2 == pytest.approx(-87.5)  # SFD −85 dBW/m² with G/T 2.5 dB/K against 0 dB/K reference
            assert row.roll_off == 0.20 and row.link_efficiency_bps_hz > 0
            assert row.modcod.startswith(("QPSK", "8PSK", "16APSK"))

    def test_the_peb_is_in_mhz_and_is_the_power_share_of_the_transponder_bandwidth(self, auto):
        for row, link in zip(auto.rows, auto.links, strict=True):
            assert row.peb_mhz == link.space_segment.power_equivalent_bandwidth_mhz
            assert row.peb_mhz == pytest.approx(link.space_segment.power_used_pct / 100.0 * TRANSPONDER_MHZ, abs=0.01)

    def test_the_rows_are_the_full_budgets_of_the_carriers(self, auto):
        assert len(auto.links) == 2
        for row, link in zip(auto.rows, auto.links, strict=True):
            assert row.hpa_power_w == link.station_power.hpa_power_w
            assert row.allocated_bandwidth_mhz == link.space_segment.allocated_bandwidth_mhz
            assert row.margin_db == pytest.approx(min(c.end_to_end.excess_margin_db for c in link.cases))

    def test_the_directions_close_with_no_surplus_margin(self, auto):
        assert auto.network_works
        assert all(r.link_works and -0.01 <= r.margin_db <= 0.05 for r in auto.rows)  # the power is the minimal one


class TestTheTransponderTotals:
    def test_the_totals_are_the_sums_of_the_rows(self, auto):
        t = auto.transponder
        assert t.carriers == 2 and t.bandwidth_mhz == TRANSPONDER_MHZ
        assert t.used_bandwidth_mhz == pytest.approx(sum(r.allocated_bandwidth_mhz for r in auto.rows))
        assert t.used_peb_mhz == pytest.approx(sum(r.peb_mhz for r in auto.rows))
        assert t.used_bandwidth_pct == pytest.approx(t.used_bandwidth_mhz / TRANSPONDER_MHZ * 100)
        assert t.used_peb_pct == pytest.approx(t.used_peb_mhz / TRANSPONDER_MHZ * 100, abs=0.05)

    def test_the_carriers_share_the_operating_point_of_the_transponder(self, auto):
        for link in auto.links:
            assert link.derived.transponder_obo_db == auto.transponder.obo_db
            assert link.derived.transponder_ibo_db == auto.transponder.ibo_db
        assert auto.transponder.c_over_im_db is not None and 10.0 < auto.transponder.c_over_im_db < 30.0

    def test_a_light_load_leaves_power_spare_at_the_deepest_planned_back_off(self, auto):
        assert auto.transponder.operating_point == "spare_power"
        assert auto.transponder.obo_db == pytest.approx(6.0)
        assert auto.transponder.used_peb_pct < 97.0

    def test_the_auto_modcod_balances_bandwidth_and_power(self, auto):
        # per carrier the band share and the power share are of the same order (the crossing of the two curves)
        for link in auto.links:
            sp = link.space_segment
            assert 0.5 < sp.power_used_pct / sp.bandwidth_used_pct < 2.0
        assert any("AUTO" in note for note in auto.notes)


class TestTheBalancedOperatingPoint:
    def test_a_loaded_transponder_runs_where_the_carriers_take_all_the_output_power(self, filled):
        t = filled.transponder
        assert t.operating_point == "balanced"
        assert 1.0 < t.obo_db < 6.0
        assert t.used_peb_pct == pytest.approx(100.0, abs=1.5)
        assert t.used_bandwidth_pct == pytest.approx(98.9, abs=1.0)
        assert filled.network_works

    def test_with_two_carriers_the_c_over_im_follows_the_amplifier_law(self, filled):
        # TWTA, two carriers: the law of the two-carrier class at the IBO of the point
        ibo = calculate_ibo_from_obo(filled.transponder.obo_db, "TWTA", 2)
        assert filled.transponder.c_over_im_db == pytest.approx(c_over_im_at_ibo_db(ibo, "TWTA", "Ku"), abs=0.3)

    def test_more_than_the_transponder_can_give_is_power_limited_and_does_not_work(self, network):
        result = calculate(network, network_data(25.0, 25.0, ("8PSK", "3/4"), ("8PSK", "3/4")))
        assert result.transponder.operating_point == "power_limited"
        assert result.transponder.obo_db == 1.0 and result.transponder.used_peb_pct > 100.0
        assert not result.network_works and result.transponder.used_peb_pct > 100.0

    def test_a_typed_back_off_is_kept(self, network):
        result = calculate(network, network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0))
        assert result.transponder.operating_point == "given" and result.transponder.obo_db == 3.0


class TestIdentityWithThePlainBudget:
    """A network is made of ordinary budgets: the same inputs give the same numbers."""

    def plain(self, use_case, uplink, downlink, rate, modcod, carriers, **transponder):
        return use_case.execute(
            BudgetRequest.model_validate(
                {
                    "uplink": {"site": {**uplink, "frequency_ghz": 14.2}},
                    "downlink": {"site": {**downlink, "frequency_ghz": 11.5}},
                    "satellite": {"longitude_deg": 42.0, "transponder": {**TRANSPONDER, "carriers": carriers, **transponder}},
                    "carrier": {"standard": "DVB-S2", "modulation": modcod[0], "fec_rate": modcod[1], "information_rate_mbps": rate},
                    "availability": {"overall_pct": 99.5},
                    "rainfall_map": "ITU-R P.837-7",
                }
            )
        )

    A = {"latitude_deg": 5.0, "longitude_deg": 35.0, "antenna_diameter_m": 1.2}
    B = {"latitude_deg": 6.0, "longitude_deg": 37.0, "antenna_diameter_m": 0.9}

    def test_one_direction_with_a_fixed_modcod_is_the_plain_budget_of_a_lone_carrier(self, network, use_case):
        data = network_data(4.0, None, ("QPSK", "3/4"), None)
        data["links"] = data["links"][:1]
        row = calculate(network, data).rows[0]
        plain = self.plain(use_case, self.A, self.B, 4.0, ("QPSK", "3/4"), carriers=1)
        assert row.hpa_power_w == pytest.approx(plain.station_power.hpa_power_w, rel=1e-9)
        assert row.peb_mhz == pytest.approx(plain.space_segment.power_equivalent_bandwidth_mhz, rel=1e-9)

    def test_two_directions_with_fixed_modcods_and_a_typed_back_off_are_two_plain_budgets_of_a_shared_transponder(self, network, use_case):
        result = calculate(network, network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "1/2"), obo_total_db=3.0))
        first = self.plain(use_case, self.A, self.B, 4.0, ("QPSK", "3/4"), carriers=2, obo_total_db=3.0)
        second = self.plain(use_case, self.B, self.A, 2.0, ("QPSK", "1/2"), carriers=2, obo_total_db=3.0)
        assert result.rows[0].hpa_power_w == pytest.approx(first.station_power.hpa_power_w, rel=1e-9)
        assert result.rows[1].hpa_power_w == pytest.approx(second.station_power.hpa_power_w, rel=1e-9)
        assert result.rows[0].modcod == "QPSK 3/4" and result.rows[1].modcod == "QPSK 1/2"


class TestTheRollOff:
    def test_a_smaller_roll_off_takes_less_band(self, network):
        wide = calculate(network, network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0))
        data = network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0)
        for link in data["links"]:
            link["carrier"]["roll_off"] = 0.05
        narrow = calculate(network, data)
        assert [r.roll_off for r in narrow.rows] == [0.05, 0.05]
        for w, n in zip(wide.rows, narrow.rows, strict=True):
            assert n.allocated_bandwidth_mhz == pytest.approx(w.allocated_bandwidth_mhz * 1.05 / 1.20, rel=0.02)


class TestFillTheTransponder:
    @pytest.fixture(scope="class")
    def result(self, network):
        data = network_data()
        data["task"] = "fill_transponder"
        for link in data["links"]:
            link["carrier"].pop("information_rate_mbps")
        data["links"][0]["weight"] = 2.0
        return calculate(network, data)

    def test_the_rates_follow_the_weights(self, result):
        a, b = result.rows
        assert a.information_rate_mbps / b.information_rate_mbps == pytest.approx(2.0, rel=0.01)

    def test_the_transponder_is_used_up(self, result):
        t = result.transponder
        assert result.network_works
        assert max(t.used_bandwidth_pct, t.used_peb_pct) == pytest.approx(100.0, abs=2.0)
        assert t.used_bandwidth_pct <= 100.0 + 1e-6 and t.used_peb_pct <= 101.0

    def test_it_says_what_was_found(self, result):
        assert any(note.startswith("Rates found") for note in result.notes)


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestTheApi:
    def test_the_endpoint_returns_the_table(self, client):
        response = client.post("/api/v1/network/calculate", json=network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0))
        assert response.status_code == 200, response.text
        body = response.json()
        assert [r["direction"] for r in body["rows"]] == ["A → B", "B → A"]
        assert body["transponder"]["operating_point"] == "given" and body["network_works"]

    @pytest.mark.parametrize(
        ("change", "text"),
        [
            (lambda d: d["stations"][1].update(name="A"), "unique"),
            (lambda d: d["links"][0].update(destination="C"), "does not exist"),
            (lambda d: d["links"][0].update(destination="A"), "two different stations"),
            (lambda d: d["links"][1].update(source="A", destination="B"), "same direction"),
            (lambda d: d["links"][0]["carrier"].pop("information_rate_mbps"), "needs an information rate"),
            (lambda d: d["links"][0]["carrier"].update(modulation="QPSK"), "together"),
            (lambda d: d.update(availability={}), "availability"),
            (lambda d: d.update(topology="star"), "point_to_point"),
        ],
    )
    def test_a_wrong_network_is_refused_with_the_reason(self, client, change, text):
        data = copy.deepcopy(network_data())
        change(data)
        response = client.post("/api/v1/network/calculate", json=data)
        assert response.status_code == 422 and text in response.text


class TestTheFreeBand:
    """Only the free band is given (18 MHz of the 36 MHz transponder): the highest rates that fit its band and its PEB budget."""

    @pytest.fixture(scope="class")
    def result(self, network):
        data = network_data()
        data["task"] = "fill_transponder"
        data["free_bandwidth_mhz"] = 18.0
        for link in data["links"]:
            link["carrier"].pop("information_rate_mbps")
        return calculate(network, data)

    def test_the_carriers_together_fit_the_band_and_the_peb_budget_and_use_them_up(self, result):
        t = result.transponder
        assert t.free_bandwidth_mhz == 18.0 and t.bandwidth_mhz == TRANSPONDER_MHZ
        assert t.used_bandwidth_mhz <= 18.0 + 1e-6 and t.used_peb_mhz <= 18.0 * 1.001
        assert max(t.used_bandwidth_mhz, t.used_peb_mhz) >= 0.98 * 18.0
        assert result.network_works

    def test_percentages_are_of_the_free_band(self, result):
        t = result.transponder
        assert t.used_bandwidth_pct == pytest.approx(t.used_bandwidth_mhz / 18.0 * 100)
        assert t.used_peb_pct == pytest.approx(t.used_peb_mhz / 18.0 * 100)

    def test_equal_weights_give_equal_rates_in_both_directions(self, result):
        a, b = result.rows
        assert a.information_rate_mbps == pytest.approx(b.information_rate_mbps, rel=0.01)

    def test_only_the_network_has_to_be_balanced_a_carrier_may_take_more_band_and_less_power_than_its_neighbour(self, result):
        a, b = result.rows
        assert (a.allocated_bandwidth_mhz - a.peb_mhz) * (b.allocated_bandwidth_mhz - b.peb_mhz) < 0  # one is band-heavy, the other power-heavy

    def test_the_others_share_the_transponder_so_the_law_of_three_and_more_carriers_applies(self, network):
        whole = calculate(network, network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0))
        data = network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0)
        data["free_bandwidth_mhz"] = 18.0
        part = calculate(network, data)
        assert whole.transponder.ibo_db == pytest.approx(7.39, abs=0.05)  # TWTA, two carriers at OBO 3 dB
        assert part.transponder.ibo_db == pytest.approx(6.29, abs=0.05)  # three and more
        assert any("Free band 18 MHz" in note for note in part.notes)

    def test_the_given_rates_must_fit_the_free_band_or_the_network_does_not_work(self, network):
        data = network_data(20.0, 20.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0)
        data["free_bandwidth_mhz"] = 18.0
        assert not calculate(network, data).network_works

    def test_a_free_band_wider_than_the_transponder_is_refused(self, network):
        data = network_data()
        data["free_bandwidth_mhz"] = 40.0
        with pytest.raises(ValueError, match="wider than the transponder"):
            NetworkRequest.model_validate(data)


class TestTheStandards:
    def test_each_direction_has_its_own_standard_and_the_row_names_it(self, network):
        data = network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0)
        data["links"][1]["carrier"]["standard"] = "DVB-S2X"
        result = calculate(network, data)
        assert [r.standard for r in result.rows] == ["DVB-S2", "DVB-S2X"]

    def test_a_modcod_that_only_dvb_s2x_has_works_in_that_standard_and_not_in_the_other(self, network):
        data = network_data(4.0, 2.0, ("QPSK", "13/45"), ("QPSK", "3/4"), obo_total_db=3.0)
        data["links"][0]["carrier"]["standard"] = "DVB-S2X"
        assert calculate(network, data).rows[0].modcod == "QPSK 13/45"
        data["links"][0]["carrier"]["standard"] = "DVB-S2"
        with pytest.raises(ValueError, match="not in the catalog"):
            calculate(network, data)

    def test_dvb_s2x_contains_every_modcod_of_dvb_s2_so_its_auto_choice_is_never_worse(self, network):
        def used(standard):
            data = network_data(4.0, 2.0, obo_total_db=3.0)
            for link in data["links"]:
                link["carrier"]["standard"] = standard
            t = calculate(network, data).transponder
            return max(t.used_bandwidth_pct, t.used_peb_pct)

        assert used("DVB-S2X") <= used("DVB-S2") + 0.05


class TestTheChoiceOfTheModcods:
    """The combination that uses the least of the limiting resource of the network wins; balance wins only when it is also the smaller."""

    @staticmethod
    def chooser(tables):
        from app.application.calculate_network import _Calculation, _Table
        from app.domain.waveform import ModCod

        def modcod(index):
            return ModCod("QPSK", f"{index}/10", 1.0 + index / 10, 1.0)

        request = NetworkRequest.model_validate(network_data(4.0, 2.0, obo_total_db=3.0))
        calc = _Calculation(use_case=None, network=request)  # type: ignore[arg-type]
        calc.free_mhz = 100.0  # only the ratios matter
        crafted = [_Table([modcod(j) for j in range(len(pairs))], [p[0] for p in pairs], [p[1] for p in pairs]) for pairs in tables]
        calc._table = lambda i, rate, obo: crafted[i]  # type: ignore[method-assign]
        return [m.fec_rate for m in calc._choose([4.0, 2.0], 3.0)]

    def test_an_unbalanced_network_that_uses_less_of_both_beats_a_balanced_one(self):
        # balanced (20, 19) against unbalanced (18, 16): the second is better in band and in power
        options = [(10.0, 9.5), (9.0, 8.0)]
        assert self.chooser([options, options]) == ["1/10", "1/10"]

    def test_balance_wins_when_it_is_the_smaller_of_the_limiting_resources(self):
        # (17, 17) balanced against (18, 16): the larger of the two is 17 against 18
        assert self.chooser([[(8.5, 8.5), (9.0, 8.0)], [(8.5, 8.5), (9.0, 8.0)]]) == ["0/10", "0/10"]

    def test_with_equal_limits_the_one_that_uses_less_in_total_wins(self):
        assert self.chooser([[(8.5, 8.5), (8.5, 8.0)], [(8.5, 8.5), (8.5, 8.0)]]) == ["1/10", "1/10"]

    def test_the_carriers_may_differ_one_takes_band_the_other_power(self):
        # carrier 1: (6, 10) or (12, 4); carrier 2: (12, 8) or (6, 14): the pair (6, 10) + (12, 8) gives (18, 18), the others are worse
        assert self.chooser([[(6.0, 10.0), (12.0, 4.0)], [(12.0, 8.0), (6.0, 14.0)]]) == ["0/10", "0/10"]


class TestTheBucLimit:
    """The BUC power limit of a station steers the choice of the ModCods and the rates; it does not change the calculation."""

    @staticmethod
    def fill_data(limit_b=None):
        data = network_data()
        data["task"] = "fill_transponder"
        data["free_bandwidth_mhz"] = 18.0
        for link in data["links"]:
            link["carrier"].pop("information_rate_mbps")
        if limit_b is not None:
            data["stations"][1]["max_hpa_power_w"] = limit_b
        return data

    def test_a_limit_that_does_not_bite_changes_nothing(self, network):
        free = calculate(network, network_data(4.0, 2.0, obo_total_db=3.0))
        limited_data = network_data(4.0, 2.0, obo_total_db=3.0)
        limited_data["stations"][0]["max_hpa_power_w"] = 1000.0
        limited = calculate(network, limited_data)
        assert [(r.modcod, r.hpa_power_w, r.peb_mhz) for r in limited.rows] == [(r.modcod, r.hpa_power_w, r.peb_mhz) for r in free.rows]
        assert [r.hpa_limit_w for r in limited.rows] == [1000.0, None]
        assert not limited.validity or all("hpa_limit" not in note.code for note in limited.validity)

    def test_the_limit_makes_the_program_choose_a_less_demanding_modcod_for_the_given_rate(self, network):
        free = calculate(network, network_data(10.0, 2.0, obo_total_db=3.0))
        limit = 0.85 * free.rows[0].hpa_power_w
        data = network_data(10.0, 2.0, obo_total_db=3.0)
        data["stations"][0]["max_hpa_power_w"] = limit
        limited = calculate(network, data)
        assert limited.rows[0].hpa_power_w <= limit * 1.006
        assert limited.rows[0].modcod != free.rows[0].modcod
        assert limited.rows[0].allocated_bandwidth_mhz > free.rows[0].allocated_bandwidth_mhz  # less power is paid for with more band
        assert limited.rows[0].information_rate_mbps == 10.0 and limited.rows[0].margin_db == pytest.approx(0.0, abs=0.05)

    def test_in_the_free_band_the_limit_lowers_the_rates_and_the_station_stops_at_it(self, network):
        free = calculate(network, self.fill_data())
        limited = calculate(network, self.fill_data(limit_b=40.0))
        assert free.rows[1].hpa_power_w > 150.0  # without the limit the small station would need an unreal BUC
        assert limited.rows[1].hpa_power_w <= 40.0 * 1.006
        assert limited.rows[1].hpa_power_w >= 0.9 * 40.0
        assert limited.rows[0].information_rate_mbps < free.rows[0].information_rate_mbps
        assert limited.rows[0].information_rate_mbps == pytest.approx(limited.rows[1].information_rate_mbps, rel=0.01)  # the ratio of the weights
        t = limited.transponder
        assert t.used_bandwidth_mhz <= 18.0 + 1e-6 and t.used_peb_mhz <= 18.0 * 1.001

    def test_when_no_modcod_can_do_it_the_reason_and_the_least_power_are_said(self, network):
        data = network_data(4.0, 2.0)
        data["stations"][0]["max_hpa_power_w"] = 0.5
        with pytest.raises(ValueError, match=r"BUC limit of A is 0.5 W"):
            calculate(network, data)

    def test_what_is_given_is_calculated_as_it_is_and_the_excess_is_a_warning(self, network):
        free = calculate(network, network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0))
        data = network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0)
        data["stations"][0]["max_hpa_power_w"] = 5.0
        limited = calculate(network, data)
        assert [r.hpa_power_w for r in limited.rows] == [r.hpa_power_w for r in free.rows]
        warning = next(note for note in limited.validity if note.code == "A → B:hpa_limit")
        assert warning.severity == "warning" and "exceeds the BUC limit of A (5 W)" in warning.message and "steers only the choice" in warning.message

    def test_a_station_with_a_given_power_is_not_sized_so_its_limit_has_nothing_to_steer(self, network):
        data = network_data(4.0, 2.0, ("QPSK", "3/4"), ("QPSK", "3/4"), obo_total_db=3.0)
        data["stations"][0].update(hpa_power_w=60.0, max_hpa_power_w=40.0)
        result = calculate(network, data)
        assert result.rows[0].hpa_power_w == pytest.approx(60.0, rel=1e-6)


class TestTheBucSummary:
    """The result of choosing the BUC: what each station needs and the largest BUC of the network."""

    def test_every_sending_station_has_its_power_and_the_largest_is_named(self, auto):
        buc = auto.buc
        assert [b.station for b in buc.stations] == ["A", "B"]
        assert [b.power_w for b in buc.stations] == [r.hpa_power_w for r in auto.rows]
        assert [b.antenna_diameter_m for b in buc.stations] == [1.2, 0.9]
        assert buc.max_power_w == max(r.hpa_power_w for r in auto.rows)
        assert buc.max_station == max(auto.rows, key=lambda r: r.hpa_power_w).source
        assert any(note.startswith("BUC: the largest in the network") for note in auto.notes)

    def test_a_station_with_a_limit_shows_the_share_of_it(self, network):
        data = TestTheBucLimit.fill_data(limit_b=40.0)
        buc = calculate(network, data).buc
        b = next(x for x in buc.stations if x.station == "B")
        assert b.limit_w == 40.0 and 90.0 <= b.share_of_limit_pct <= 100.6
        assert next(x for x in buc.stations if x.station == "A").share_of_limit_pct is None


class TestGivenModCodOutOfReach:
    """A ModCod the user gave that no uplink power closes: the network shows the best effort, as a single budget does."""

    def test_the_network_is_calculated_with_a_negative_margin_not_refused(self, network):
        # 32APSK 9/10 требует Es/No около 16 дБ, а C/IM общего транспондера ниже: недостижимо при любой мощности
        result = calculate(network, network_data(modcod_ab=("32APSK", "9/10"), modcod_ba=("QPSK", "3/4")))
        ab = next(row for row in result.rows if row.direction.startswith("A"))
        assert ab.link_works is False and ab.margin_db < 0
        assert result.network_works is False
        assert any("link.unreachable" in note.code for note in result.validity)

    def test_the_auto_choice_still_leaves_such_a_modcod_out(self, auto):
        assert auto.network_works and all(row.link_works for row in auto.rows)
