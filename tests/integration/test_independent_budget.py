"""
Independent audit of the arithmetic of the budget.

A fully explicit request (nothing automatic) is calculated by the application and then again here, from the
textbook formulas written out in this file without calling any application code: the application's report is only
the source of the inputs that come from outside the arithmetic — the slant ranges and the atmospheric attenuations
(ITU-R models, checked elsewhere). Every row of the report that follows from them is recomputed and compared.
"""
import math

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db.session import get_session
from app.main import app

C = 299_792_458.0
K_DB = 10 * math.log10(1.380649e-23)  # −228.5991 dBW/K/Hz


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def explicit_request():
    def site(lat, lon, f, d, eff, coupling, mispoint):
        return {
            "latitude_deg": lat, "longitude_deg": lon, "altitude_m": 150.0, "frequency_ghz": f, "polarization_tilt_deg": 45.0,
            "antenna_diameter_m": d, "antenna_efficiency": eff, "coupling_loss_db": coupling, "mispoint_loss_db": mispoint,
            "other_losses_db": 0.3, "station_type": "VSAT",
        }

    densities = {"adjacent_channel_dbhz": 142.0, "adjacent_satellite_dbhz": 108.0, "co_channel_dbhz": 112.0}
    return {
        "uplink": {
            "site": site(8.0, 38.0, 6.1, 3.7, 0.65, 0.3, 0.2),
            "interference": densities, "hpa_c_over_imo_dbhz": 138.0, "hpa_type": "SSPA", "hpa_output_backoff_db": 1.5,
            "power_control_db": 0.0, "carriers_per_hpa": 1, "eirp_dbw": 62.0,
        },
        "downlink": {
            "site": site(10.0, 40.0, 3.8, 3.0, 0.70, 0.3, 0.08),
            "interference": densities, "antenna_noise_temperature_k": 48.0, "lnb_noise_figure_db": 0.6,
            "reference_temperature_k": 290.0, "mean_radiating_temperature_k": 280.0,
        },
        "satellite": {
            "longitude_deg": 50.0,
            "transponder": {
                "type": "TWTA", "sfd_reference_dbw_m2": -88.0, "g_over_t_reference_db_k": 0.0, "g_over_t_uplink_db_k": -1.5,
                "attenuator_pad_db": 0.5, "eirp_saturation_dbw": 38.0, "bandwidth_mhz": 36.0, "ibo_total_db": 6.0,
                "obo_total_db": 3.5, "c_over_im_db": 20.0, "carriers": 3,
            },
        },
        "carrier": {
            "standard": "DVB-S2", "modulation": "8PSK", "fec_rate": "3/4", "information_rate_mbps": 30.0, "overhead_pct": 2.0,
            "roll_off": 0.2, "spacing_factor": 1.25, "allocation_step_mhz": 0.01, "implementation_loss_db": 0.4, "system_margin_db": 0.8,
        },
        "availability": {"overall_pct": 99.9, "uplink_pct": 99.95},
    }


def db(x):
    return 10 * math.log10(x)


def comb(*values):
    """Sum of noise powers, expressed as one C/N."""
    return -db(sum(10 ** (-v / 10) for v in values))


@pytest.fixture
def pair(client):
    request = explicit_request()
    response = client.post("/api/v1/budget", json=request)
    assert response.status_code == 200, response.text
    return request, response.json()


class TestAntennaAndPath:
    def test_antenna_gain_and_free_space_loss(self, pair):
        request, body = pair
        for leg, general, case_key in (("uplink", "uplink_general", "uplink"), ("downlink", "downlink_general", "downlink")):
            site = request[leg]["site"]
            f = site["frequency_ghz"] * 1e9
            gain = db(site["antenna_efficiency"] * (math.pi * site["antenna_diameter_m"] * f / C) ** 2)
            assert body[general]["antenna_gain_dbi"] == pytest.approx(gain, abs=0.006)
            fspl = 20 * math.log10(4 * math.pi * body[general]["distance_km"] * 1e3 * f / C)
            assert body["cases"][0][case_key]["fspl_db"] == pytest.approx(fspl, abs=0.006)

    def test_the_delay_and_downtime(self, pair):
        _, body = pair
        assert body["uplink_general"]["delay_s"] == pytest.approx(body["uplink_general"]["distance_km"] * 1e3 / C, rel=1e-5)
        assert body["uplink_general"]["downtime_hours"] == pytest.approx((100 - 99.95) / 100 * 8766, abs=0.001)


class TestCarrierRates:
    def test_symbol_rate_bandwidths_and_efficiency(self, pair):
        request, body = pair
        s = body["space_segment"]
        eta = 2.228124  # 8PSK 3/4, ETSI EN 302 307-1 Table 13
        symbol_rate = 30.0 * 1.02 / eta
        assert s["symbol_rate_msps"] == pytest.approx(symbol_rate, abs=0.0001)
        assert s["transmit_rate_mbps"] == pytest.approx(symbol_rate * 3, abs=0.0001)
        assert s["occupied_bandwidth_mhz"] == pytest.approx(symbol_rate * 1.2, abs=0.0001)
        assert s["minimum_allocated_bandwidth_mhz"] == pytest.approx(symbol_rate * 1.25, abs=0.0001)
        assert s["allocated_bandwidth_mhz"] == pytest.approx(math.ceil(symbol_rate * 1.25 / 0.01 - 1e-9) * 0.01, abs=1e-6)
        assert s["noise_bandwidth_dbhz"] == pytest.approx(db(symbol_rate * 1e6), abs=0.006)
        assert s["bandwidth_used_pct"] == pytest.approx(s["allocated_bandwidth_mhz"] / 36.0 * 100, abs=0.006)
        assert body["derived"]["fec_rate_effective"] == pytest.approx(eta / 3, abs=0.0001)


class TestTransponderAndUplink:
    def test_saturation_drive_and_back_off_per_carrier(self, pair):
        request, body = pair
        sfd_eff = -88.0 - (-1.5 - 0.0) + 0.5
        assert body["derived"]["effective_sfd_dbw_m2"] == pytest.approx(sfd_eff, abs=0.006)
        distance = body["uplink_general"]["distance_km"] * 1e3
        clear = body["cases"][0]["uplink"]
        eirp_sat = sfd_eff + db(4 * math.pi * distance**2) + clear["attenuation"]["total_db"] + 0.2 + 0.3
        assert body["saturation"]["uplink_eirp_for_saturation_dbw"] == pytest.approx(eirp_sat, abs=0.012)
        assert clear["ibo_per_carrier_db"] == pytest.approx(eirp_sat - 62.0, abs=0.012)

    def test_uplink_carrier_to_noise_in_every_case(self, pair):
        request, body = pair
        gain_over_t = -1.5
        for case in body["cases"]:
            up = case["uplink"]
            losses = 0.2 + up["fspl_db"] + up["attenuation"]["total_db"] + 0.3
            c_no = 62.0 - losses + gain_over_t - K_DB
            assert up["c_over_no_dbhz"] == pytest.approx(c_no, abs=0.012), case["name"]

    def test_the_fade_only_changes_the_carrier_of_its_leg(self, pair):
        _, body = pair
        clear, rain_up, rain_dn = body["cases"]
        fade = rain_up["uplink"]["attenuation"]["total_db"] - clear["uplink"]["attenuation"]["total_db"]
        assert rain_up["uplink"]["ibo_per_carrier_db"] - clear["uplink"]["ibo_per_carrier_db"] == pytest.approx(fade, abs=0.012)
        assert rain_dn["uplink"]["ibo_per_carrier_db"] == pytest.approx(clear["uplink"]["ibo_per_carrier_db"], abs=1e-9)
        assert rain_up["uplink"]["eirp_dbw"] == clear["uplink"]["eirp_dbw"] == 62.0  # без регулировки мощности

    def test_the_carrier_share_of_the_transponder_power(self, pair):
        _, body = pair
        clear = body["cases"][0]
        share = 10 ** (-(clear["uplink"]["ibo_per_carrier_db"] - 6.0) / 10)
        assert body["space_segment"]["power_used_pct"] == pytest.approx(share * 100, abs=0.05)
        assert body["space_segment"]["power_equivalent_bandwidth_mhz"] == pytest.approx(share * 36.0, abs=0.01)
        # то же через выходную мощность: EIRP несущей / (EIRP насыщения − OBO)
        by_output = 10 ** ((clear["downlink"]["eirp_per_carrier_dbw"] - (38.0 - 3.5)) / 10)
        assert by_output == pytest.approx(share, rel=2e-3)


class TestDownlink:
    def test_output_back_off_and_carrier_eirp(self, pair):
        _, body = pair
        for case in body["cases"]:
            up, down = case["uplink"], case["downlink"]
            obo_pc = 3.5 + (up["ibo_per_carrier_db"] - 6.0)
            assert down["obo_per_carrier_db"] == pytest.approx(obo_pc, abs=0.012), case["name"]
            assert down["eirp_per_carrier_dbw"] == pytest.approx(38.0 - obo_pc, abs=0.012), case["name"]

    def test_system_noise_and_figure_of_merit(self, pair):
        request, body = pair
        gain = body["downlink_general"]["antenna_gain_dbi"]
        lnb = 290.0 * (10 ** (0.6 / 10) - 1)
        loss = 10 ** (0.3 / 10)
        for case in body["cases"]:
            down = case["downlink"]
            # дождь и облака поглощают и излучают; сцинтилляция шум не создаёт; антенный шум проходит через фидер
            # вместе с космическим фоном, а фидер добавляет свой тепловой шум
            # Земля и перелив антенны (то, что сверх шума неба в ясную погоду) дождём не ослабляются
            absorption_db = down["attenuation"]["rain_db"] + down["attenuation"]["cloud_db"]
            inverse = 10 ** (-absorption_db / 10)
            clear_gas_db = body["cases"][0]["downlink"]["attenuation"]["gaseous_db"]
            clear_sky_k = 275.0 * (1 - 10 ** (-clear_gas_db / 10)) + 2.725 * 10 ** (-clear_gas_db / 10)
            ground = max(0.0, 48.0 - clear_sky_k)
            sky = (48.0 - ground + 2.725) * inverse + 280.0 * (1 - inverse) + ground
            t_sys = sky / loss + 290.0 * (1 - 1 / loss) + lnb
            # затухания в ответе округлены до 0.01 дБ (дождь и облака — каждое отдельно): ≈ 0.4 К на 0.01 дБ
            assert down["system_noise_k"] == pytest.approx(t_sys, abs=0.5), case["name"]
            assert down["g_over_t_db_k"] == pytest.approx(gain - 0.3 - db(t_sys), abs=0.01), case["name"]

    def test_noise_increase_and_degradation(self, pair):
        _, body = pair
        clear_noise = body["cases"][0]["downlink"]["system_noise_k"]
        for case in body["cases"]:
            down = case["downlink"]
            increase = db(down["system_noise_k"] / clear_noise)
            assert down["noise_increase_db"] == pytest.approx(increase, abs=0.012)
            extra_fade = down["attenuation"]["total_db"] - body["cases"][0]["downlink"]["attenuation"]["total_db"]
            assert down["degradation_db"] == pytest.approx(extra_fade + increase, abs=0.012)

    def test_downlink_carrier_to_noise(self, pair):
        request, body = pair
        for case in body["cases"]:
            down = case["downlink"]
            losses = 0.08 + down["fspl_db"] + down["attenuation"]["total_db"] + 0.3
            c_no = down["eirp_per_carrier_dbw"] - losses + down["g_over_t_db_k"] - K_DB
            assert down["c_over_no_dbhz"] == pytest.approx(c_no, abs=0.015), case["name"]


class TestInterferenceAndTotals:
    def test_interference_densities_become_c_over_i(self, pair):
        _, body = pair
        nb = body["space_segment"]["noise_bandwidth_dbhz"]
        clear = body["cases"][0]
        up, down = clear["uplink"], clear["downlink"]
        for key, density in (("adjacent_channel_db", 142.0), ("adjacent_satellite_db", 108.0)):
            assert up["interference"][key] == pytest.approx(density - nb - up["ibo_per_carrier_db"], abs=0.012)
            assert down["interference"][key] == pytest.approx(density - nb - down["obo_per_carrier_db"], abs=0.012)
        # совмещённая помеха идёт тем же путём, что и несущая: её back-off — в ясную погоду, она не замирает вместе с несущей
        for case in body["cases"]:
            assert case["uplink"]["interference"]["co_channel_db"] == pytest.approx(112.0 - nb - clear["uplink"]["ibo_per_carrier_db"], abs=0.012)
        # C/IMo относится к насыщению усилителя, а несущая ниже его на выходной бэк-офф HPA
        hpa_obo = body["station_power"]["hpa_output_backoff_db"]
        assert up["interference"]["intermodulation_db"] == pytest.approx(138.0 - nb - hpa_obo, abs=0.012)
        assert down["interference"]["intermodulation_db"] == 20.0

    def test_totals_are_the_sums_of_noise_powers(self, pair):
        _, body = pair
        for case in body["cases"]:
            up, down, end = case["uplink"], case["downlink"], case["end_to_end"]
            c_no = comb(up["c_over_no_dbhz"], down["c_over_no_dbhz"])
            assert end["c_over_no_dbhz"] == pytest.approx(c_no, abs=0.02), case["name"]
            nb = body["space_segment"]["noise_bandwidth_dbhz"]
            assert end["c_over_n_db"] == pytest.approx(c_no - nb, abs=0.02)
            for key in ("adjacent_channel_db", "adjacent_satellite_db", "co_channel_db", "intermodulation_db"):
                assert end["interference"][key] == pytest.approx(comb(up["interference"][key], down["interference"][key]), abs=0.02), (case["name"], key)
            c_i = comb(*(end["interference"][k] for k in ("adjacent_channel_db", "adjacent_satellite_db", "co_channel_db", "intermodulation_db")))
            assert end["c_over_i_db"] == pytest.approx(c_i, abs=0.02)
            assert end["c_over_ni_db"] == pytest.approx(comb(end["c_over_n_db"], c_i), abs=0.02)

    def test_margin_and_energy_per_bit(self, pair):
        _, body = pair
        eta = 2.228124
        for case in body["cases"]:
            end = case["end_to_end"]
            assert end["eb_over_nio_db"] == pytest.approx(end["c_over_ni_db"] - db(eta), abs=0.012)
            assert end["net_es_over_nio_db"] == pytest.approx(end["c_over_ni_db"] - 0.4 - 0.8, abs=0.012)
            assert end["required_es_over_nio_db"] == 7.91  # ETSI EN 302 307-1, 8PSK 3/4
            assert end["excess_margin_db"] == pytest.approx(end["net_es_over_nio_db"] - 7.91, abs=0.012)

    def test_the_link_works_exactly_when_all_margins_are_non_negative(self, pair):
        _, body = pair
        assert body["link_works"] == all(c["end_to_end"]["excess_margin_db"] >= 0 for c in body["cases"])


class TestStationPower:
    def test_hpa_power_from_the_eirp(self, pair):
        _, body = pair
        gain = body["uplink_general"]["antenna_gain_dbi"]
        hpa_dbw = 62.0 - gain + 1.5 + 0.3
        sp = body["station_power"]
        assert sp["flange_power_dbw"] == pytest.approx(62.0 - gain, abs=0.012)
        assert sp["hpa_power_dbw"] == pytest.approx(hpa_dbw, abs=0.012)
        assert sp["hpa_power_w"] == pytest.approx(10 ** (hpa_dbw / 10), rel=0.004)

    def test_eirp_densities(self, pair):
        _, body = pair
        nb = body["space_segment"]["noise_bandwidth_dbhz"]
        clear = body["cases"][0]
        gain = body["uplink_general"]["antenna_gain_dbi"]
        assert clear["eirp_density"]["flange_transmit_dbw_hz"] == pytest.approx(62.0 - gain - nb, abs=0.012)
        assert clear["eirp_density"]["satellite_dbw_hz"] == pytest.approx(clear["downlink"]["eirp_per_carrier_dbw"] - nb, abs=0.012)


class TestAvailability:
    def test_the_legs_are_what_was_given_and_the_product_is_the_total(self, pair):
        _, body = pair
        d = body["derived"]
        assert d["uplink_availability_pct"] == 99.95
        assert d["uplink_availability_pct"] / 100 * d["downlink_availability_pct"] / 100 * 100 == pytest.approx(99.9, abs=2e-4)

    def test_worst_month_follows_itu_r_p841(self, pair):
        _, body = pair
        # p_w = 2.85 · p^0.87 (в процентах времени), доступность худшего месяца = 100 − p_w
        for general, availability in (("uplink_general", 99.95), ("downlink_general", body["derived"]["downlink_availability_pct"])):
            p = 100 - availability
            assert body[general]["worst_month_availability_pct"] == pytest.approx(100 - 2.85 * p**0.87, abs=0.0006)


class TestAtmosphere:
    """The ITU-R models called directly (the library `itur`), without the application's wrapper."""

    def itur_components(self, lat, lon, f, elevation, exceedance, diameter, efficiency):
        import itur

        values = itur.atmospheric_attenuation_slant_path(
            lat, lon, f, elevation, exceedance, diameter, hs=0.150, eta=efficiency, tau=45.0, return_contributions=True
        )
        return [float(getattr(v, "value", v)) for v in values]  # gas, cloud, rain, scintillation, total

    def test_the_faded_leg_matches_the_library(self, pair):
        request, body = pair
        up_site, down_site = request["uplink"]["site"], request["downlink"]["site"]
        gas, cloud, rain, scint, total = self.itur_components(
            up_site["latitude_deg"], up_site["longitude_deg"], up_site["frequency_ghz"], body["uplink_general"]["elevation_deg"],
            100 - 99.95, up_site["antenna_diameter_m"], up_site["antenna_efficiency"],
        )
        faded = body["cases"][1]["uplink"]["attenuation"]  # Rain Up
        for key, value in (("gaseous_db", gas), ("cloud_db", cloud), ("rain_db", rain), ("scintillation_db", scint), ("total_db", total)):
            assert faded[key] == pytest.approx(value, abs=0.011), key
        d = body["derived"]["downlink_availability_pct"]
        gas, cloud, rain, scint, total = self.itur_components(
            down_site["latitude_deg"], down_site["longitude_deg"], down_site["frequency_ghz"], body["downlink_general"]["elevation_deg"],
            100 - d, down_site["antenna_diameter_m"], down_site["antenna_efficiency"],
        )
        faded = body["cases"][2]["downlink"]["attenuation"]  # Rain Dn
        for key, value in (("gaseous_db", gas), ("rain_db", rain), ("total_db", total)):
            assert faded[key] == pytest.approx(value, abs=0.02), key

    def test_the_total_is_the_combination_of_itu_r_p618_not_the_plain_sum(self, pair):
        _, body = pair
        for case in body["cases"]:
            for leg in ("uplink", "downlink"):
                a = case[leg]["attenuation"]
                combined = a["gaseous_db"] + math.sqrt((a["rain_db"] + a["cloud_db"]) ** 2 + a["scintillation_db"] ** 2)
                assert a["total_db"] == pytest.approx(combined, abs=0.011), (case["name"], leg)

    def test_the_other_leg_stays_clear_in_a_single_rain_case(self, pair):
        _, body = pair
        clear, rain_up, rain_dn = body["cases"]
        assert rain_up["downlink"]["attenuation"] == clear["downlink"]["attenuation"]
        assert rain_dn["uplink"]["attenuation"] == clear["uplink"]["attenuation"]
        assert clear["uplink"]["attenuation"]["rain_db"] == 0.0 and clear["uplink"]["attenuation"]["cloud_db"] == 0.0
        assert rain_up["uplink"]["attenuation"]["rain_db"] > 0 and rain_dn["downlink"]["attenuation"]["rain_db"] > 0


class TestGeometry:
    def test_elevation_azimuth_and_range_against_an_independent_geodesy(self, pair):
        request, body = pair
        # Независимый расчёт: геодезические координаты → ECEF (WGS84) → местные ENU; спутник на экваторе, радиус 42164.17 км
        a, f_flat = 6378.137, 1 / 298.257223563
        e2 = f_flat * (2 - f_flat)
        for leg, general in (("uplink", "uplink_general"), ("downlink", "downlink_general")):
            site = request[leg]["site"]
            lat, lon, h = math.radians(site["latitude_deg"]), math.radians(site["longitude_deg"]), site["altitude_m"] / 1000
            n = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
            station = ((n + h) * math.cos(lat) * math.cos(lon), (n + h) * math.cos(lat) * math.sin(lon), (n * (1 - e2) + h) * math.sin(lat))
            sat_lon = math.radians(request["satellite"]["longitude_deg"])
            r_geo = 6378.137 + 35786.0
            satellite = (r_geo * math.cos(sat_lon), r_geo * math.sin(sat_lon), 0.0)
            d = [s - t for s, t in zip(satellite, station, strict=True)]
            east = -math.sin(lon) * d[0] + math.cos(lon) * d[1]
            north = -math.sin(lat) * math.cos(lon) * d[0] - math.sin(lat) * math.sin(lon) * d[1] + math.cos(lat) * d[2]
            up = math.cos(lat) * math.cos(lon) * d[0] + math.cos(lat) * math.sin(lon) * d[1] + math.sin(lat) * d[2]
            rng = math.sqrt(east**2 + north**2 + up**2)
            assert body[general]["distance_km"] == pytest.approx(rng, abs=0.5)
            assert body[general]["elevation_deg"] == pytest.approx(math.degrees(math.asin(up / rng)), abs=0.01)
            assert body[general]["azimuth_deg"] == pytest.approx(math.degrees(math.atan2(east, north)) % 360, abs=0.01)
