import math

import pytest
from fastapi.testclient import TestClient

from app.calculations.antenna_patterns import s465_gain_dbi, s580_gain_dbi, s731_cross_polar_gain_dbi
from app.calculations.cn import combine_cn_db
from app.calculations.geometry import calculate_satellite_separation
from app.calculations.interference import adjacent_satellite_density_dbhz
from app.infrastructure.db.session import get_session
from app.main import app


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def plain(budget_data):
    """The synthetic scenario without any manual interference densities."""
    budget_data["uplink"].pop("interference")
    budget_data["downlink"].pop("interference")
    return budget_data


def post(client, data, expected=200):
    response = client.post("/api/v1/budget", json=data)
    assert response.status_code == expected, response.text
    return response.json()


def clear_case(body):
    return body["cases"][0]


class TestDensityFormula:
    def test_equal_neighbour_is_the_bandwidth_plus_the_discrimination(self):
        assert adjacent_satellite_density_dbhz(36e6, 25.0) == pytest.approx(10 * math.log10(36e6) + 25.0)

    def test_a_longer_path_a_weaker_neighbour_and_a_narrower_overlap(self):
        base = adjacent_satellite_density_dbhz(36e6, 25.0)
        assert adjacent_satellite_density_dbhz(36e6, 25.0, path_difference_db=0.1) == pytest.approx(base + 0.1)
        assert adjacent_satellite_density_dbhz(36e6, 25.0, power_offset_db=3.0) == pytest.approx(base - 3.0)
        assert adjacent_satellite_density_dbhz(36e6, 25.0, overlap_fraction=0.5) == pytest.approx(base + 3.0103, abs=1e-4)

    def test_no_overlap_means_no_interference(self):
        assert adjacent_satellite_density_dbhz(36e6, 25.0, overlap_fraction=0.0) == math.inf

    def test_bad_input(self):
        with pytest.raises(ValueError):
            adjacent_satellite_density_dbhz(0.0, 25.0)
        with pytest.raises(ValueError):
            adjacent_satellite_density_dbhz(36e6, 25.0, overlap_fraction=1.5)


class TestNeighbourInTheReport:
    def test_the_density_matches_an_independent_calculation(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0}]
        body = post(client, plain)
        [neighbour] = body["adjacent_satellites"]
        site = plain["downlink"]["site"]
        separation = calculate_satellite_separation(
            site["latitude_deg"], site["longitude_deg"], 42.0, 45.0, station_alt_km=site["altitude_m"] / 1000
        )
        assert neighbour["downlink"]["separation_deg"] == pytest.approx(separation.angle_deg, abs=1e-3)

        # Антенна 2.4 м на 11.5 ГГц: усиление и огибающая S.580-6 считаются независимо от приложения
        d_over_lambda = 2.4 * 11.5e9 / 299792458.0
        gain = 20 * math.log10(math.pi * 2.4 * 11.5e9 / 299792458.0) + 10 * math.log10(0.65)
        off = s580_gain_dbi(separation.angle_deg, d_over_lambda, gain)
        expected = 10 * math.log10(36e6) + (gain - off) + 20 * math.log10(separation.second_range_km / separation.first_range_km)
        assert neighbour["downlink"]["csat_over_asio_dbhz"] == pytest.approx(expected, abs=0.02)
        assert neighbour["downlink"]["discrimination_db"] == pytest.approx(gain - off, abs=0.02)
        assert neighbour["pattern"] == "ITU-R S.580-6"

    def test_it_enters_the_budget_as_the_adjacent_satellite_interference(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0}]
        body = post(client, plain)
        clear = clear_case(body)
        density = body["adjacent_satellites"][0]["downlink"]["csat_over_asio_dbhz"]
        # C/ASI = Csat/ASIo − NB − OBO на несущую; шумовая полоса — символьная скорость
        noise_bandwidth = 10 * math.log10(body["space_segment"]["symbol_rate_msps"] * 1e6)
        expected = density - noise_bandwidth - clear["downlink"]["obo_per_carrier_db"]
        assert clear["downlink"]["interference"]["adjacent_satellite_db"] == pytest.approx(expected, abs=0.02)

    def test_the_uplink_side_has_no_path_difference(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0}]
        [neighbour] = post(client, plain)["adjacent_satellites"]
        site = plain["uplink"]["site"]
        separation = calculate_satellite_separation(
            site["latitude_deg"], site["longitude_deg"], 42.0, 45.0, station_alt_km=site["altitude_m"] / 1000
        )
        d_over_lambda = 3.7 * 14.2e9 / 299792458.0
        gain = 20 * math.log10(math.pi * 3.7 * 14.2e9 / 299792458.0) + 10 * math.log10(0.65)
        off = s580_gain_dbi(separation.angle_deg, d_over_lambda, gain)
        assert neighbour["uplink"]["csat_over_asio_dbhz"] == pytest.approx(10 * math.log10(36e6) + gain - off, abs=0.02)

    def test_a_closer_neighbour_is_worse(self, client, plain):
        results = {}
        for lon in (43.0, 45.0, 50.0):
            plain["adjacent_satellites"] = [{"longitude_deg": lon}]
            results[lon] = post(client, plain)["station_power"]["hpa_power_w"]
        assert results[43.0] > results[45.0] > results[50.0]

    def test_a_neighbour_costs_power_compared_with_none(self, client, plain):
        without = post(client, plain)["station_power"]["hpa_power_w"]
        plain["adjacent_satellites"] = [{"longitude_deg": 43.0}]
        assert post(client, plain)["station_power"]["hpa_power_w"] > without

    def test_a_stronger_neighbour_is_worse_and_the_offset_is_exact(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0}]
        base = post(client, plain)["adjacent_satellites"][0]["downlink"]["csat_over_asio_dbhz"]
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0, "power_offset_db": 3.0}]
        assert post(client, plain)["adjacent_satellites"][0]["downlink"]["csat_over_asio_dbhz"] == pytest.approx(base - 3.0, abs=0.01)

    def test_the_opposite_polarization_is_far_less_harmful(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0}]
        co = post(client, plain)["adjacent_satellites"][0]
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0, "orthogonal_polarization": True}]
        cross = post(client, plain)["adjacent_satellites"][0]
        assert cross["orthogonal_polarization"] is True
        assert cross["downlink"]["csat_over_asio_dbhz"] > co["downlink"]["csat_over_asio_dbhz"] + 3
        site = plain["downlink"]["site"]
        separation = calculate_satellite_separation(site["latitude_deg"], site["longitude_deg"], 42.0, 45.0, station_alt_km=0.05)
        d_over_lambda = 2.4 * 11.5e9 / 299792458.0
        gain = 20 * math.log10(math.pi * d_over_lambda) + 10 * math.log10(0.65)
        assert cross["downlink"]["discrimination_db"] == pytest.approx(gain - s731_cross_polar_gain_dbi(separation.angle_deg, d_over_lambda, gain), abs=0.02)

    def test_the_pattern_can_be_chosen(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0}]
        s580 = post(client, plain)["adjacent_satellites"][0]
        plain["antenna_pattern"] = "ITU-R S.465-6"
        s465 = post(client, plain)["adjacent_satellites"][0]
        assert s465["pattern"] == "ITU-R S.465-6"
        assert s465["downlink"]["csat_over_asio_dbhz"] < s580["downlink"]["csat_over_asio_dbhz"]  # S.465 — на 3 дБ мягче

    def test_two_neighbours_add_up_and_the_manual_density_too(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0}, {"longitude_deg": 39.0}]
        body = post(client, plain)
        one, two = (n["downlink"]["csat_over_asio_dbhz"] for n in body["adjacent_satellites"])
        clear = clear_case(body)
        noise_bandwidth = 10 * math.log10(body["space_segment"]["symbol_rate_msps"] * 1e6)
        both = combine_cn_db(one, two) - noise_bandwidth - clear["downlink"]["obo_per_carrier_db"]
        assert clear["downlink"]["interference"]["adjacent_satellite_db"] == pytest.approx(both, abs=0.02)

        plain["downlink"]["interference"] = {"adjacent_satellite_dbhz": 112.0}
        with_manual = clear_case(post(client, plain))["downlink"]
        # Мощность подобрана заново, поэтому OBO на несущую другой — берём его из этого же отчёта
        density = combine_cn_db(one, two, 112.0)
        assert with_manual["interference"]["adjacent_satellite_db"] == pytest.approx(
            density - noise_bandwidth - with_manual["obo_per_carrier_db"], abs=0.02
        )

    def test_a_neighbour_below_the_horizon_does_not_interfere(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": -120.0}]
        body = post(client, plain)
        [neighbour] = body["adjacent_satellites"]
        assert neighbour["uplink"]["visible"] is False and neighbour["downlink"]["visible"] is False
        assert neighbour["downlink"]["csat_over_asio_dbhz"] is None
        assert clear_case(body)["downlink"]["interference"]["adjacent_satellite_db"] is None

    def test_no_spectral_overlap_means_no_interference(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0, "bandwidth_mhz": 36.0, "center_offset_mhz": 80.0}]
        [neighbour] = post(client, plain)["adjacent_satellites"]
        assert neighbour["downlink"]["overlap_pct"] == 0.0 and neighbour["downlink"]["csat_over_asio_dbhz"] is None

    def test_the_same_slot_is_an_error(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 42.0}]
        assert "same slot" in client.post("/api/v1/budget", json=plain).json()["detail"]

    def test_the_choices_made_automatically_are_listed(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0}]
        notes = {a["key"]: a for a in post(client, plain)["assumptions"]}
        assert notes["antenna_pattern"]["value"] == "ITU-R S.580-6"
        assert notes["adjacent_satellites[0].power_offset_db"]["value"] == 0.0
        assert notes["adjacent_satellites[0].bandwidth_mhz"]["value"] == 36.0
        assert "downlink.interference" not in notes  # плотность посчитана, а не «не учитывается»

    def test_no_neighbours_leaves_the_report_as_before(self, client, plain):
        body = post(client, plain)
        # без списка соседей и без галочки «типовые соседи» — типовая плотность 100 дБ·Гц (см. test_budget_auto.TestAdjacentSatelliteDefault)
        assert body["adjacent_satellites"] == []
        assumed = {a["key"]: a for a in body["assumptions"]}["downlink.interference.adjacent_satellite"]
        assert assumed["source"] == "typical" and assumed["value"] == 100.0

    def test_a_scenario_with_neighbours_roundtrips(self, client, plain):
        plain["adjacent_satellites"] = [{"longitude_deg": 45.0, "orthogonal_polarization": True}]
        saved = client.post("/api/v1/scenarios", json={"name": "ASI", "request": plain}).json()
        assert saved["request"]["adjacent_satellites"][0]["longitude_deg"] == 45.0
        assert post(client, saved["request"]) == post(client, plain)

    def test_s465_envelope_is_3_db_above_s580_in_the_near_sidelobes(self):
        assert s465_gain_dbi(3.0, 90.0, 40.0) - s580_gain_dbi(3.0, 90.0, 40.0) == pytest.approx(3.0)


class TestFrequencyReuse:
    def test_clear_sky_cross_polar_is_the_two_isolations_in_series(self, client, plain):
        plain["frequency_reuse"] = {"station_xpd_db": 30.0, "satellite_xpd_db": 30.0}
        clear = clear_case(post(client, plain))
        expected = combine_cn_db(30.0, 30.0)
        assert clear["uplink"]["interference"]["cross_polar_db"] == pytest.approx(expected, abs=0.01)
        assert clear["downlink"]["interference"]["cross_polar_db"] == pytest.approx(expected, abs=0.01)
        assert clear["end_to_end"]["interference"]["cross_polar_db"] == pytest.approx(combine_cn_db(expected, expected), abs=0.01)

    def test_rain_on_a_leg_degrades_only_that_legs_cross_polar_carrier(self, client, plain):
        plain["frequency_reuse"] = {}
        cases = {c["name"]: c for c in post(client, plain)["cases"]}
        clear_up = cases["Clear"]["uplink"]["interference"]["cross_polar_db"]
        assert cases["Rain Up"]["uplink"]["interference"]["cross_polar_db"] < clear_up - 1
        assert cases["Rain Dn"]["uplink"]["interference"]["cross_polar_db"] == pytest.approx(clear_up, abs=1e-9)
        assert cases["Rain Dn"]["downlink"]["interference"]["cross_polar_db"] < cases["Clear"]["downlink"]["interference"]["cross_polar_db"] - 1

    def test_the_rain_value_is_the_one_of_the_report(self, client, plain):
        plain["frequency_reuse"] = {"station_xpd_db": 40.0, "satellite_xpd_db": 40.0}
        body = post(client, plain)
        rain_up = {c["name"]: c for c in body["cases"]}["Rain Up"]
        xpd_rain = body["uplink_general"]["xpd_rain_db"]
        assert rain_up["uplink"]["interference"]["cross_polar_db"] == pytest.approx(combine_cn_db(40.0, 40.0, xpd_rain), abs=0.05)

    def test_reuse_costs_power_and_better_isolation_costs_less(self, client, plain):
        # без повторного использования и без типовых помех совмещённого канала, чтобы сравнивать только кросс-поляризацию
        plain["uplink"]["interference"] = plain["downlink"]["interference"] = {"none": True}
        without = post(client, plain)["station_power"]["hpa_power_w"]
        plain["frequency_reuse"] = {"station_xpd_db": 25.0, "satellite_xpd_db": 25.0}
        poor = post(client, plain)["station_power"]["hpa_power_w"]
        plain["frequency_reuse"] = {"station_xpd_db": 35.0, "satellite_xpd_db": 35.0}
        good = post(client, plain)["station_power"]["hpa_power_w"]
        assert poor > good > without

    def test_the_typical_isolation_is_recorded(self, client, plain):
        plain["frequency_reuse"] = {}
        notes = {a["key"]: a for a in post(client, plain)["assumptions"]}
        assert notes["frequency_reuse.station_xpd_db"]["value"] == 30.0
        assert notes["frequency_reuse.satellite_xpd_db"]["source"] == "typical"

    def test_without_reuse_there_is_no_cross_polar_interference(self, client, plain):
        assert clear_case(post(client, plain))["end_to_end"]["interference"]["cross_polar_db"] is None


    def test_modelling_the_reuse_replaces_the_typical_co_channel_density(self, client, plain):
        plain["frequency_reuse"] = {}
        notes = {a["key"]: a for a in post(client, plain)["assumptions"]}
        assert notes["uplink.interference.co_channel"]["source"] == "not_accounted"
        assert notes["downlink.interference.co_channel"]["source"] == "not_accounted"
        assert notes["uplink.interference.adjacent_channel"]["value"] == 142.0  # смежный канал остаётся типовым
