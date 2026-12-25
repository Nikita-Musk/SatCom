"""
Check against a published operator-grade link budget: DVB BlueBook A171-2 (Apr 2020, = ETSI TR 102 376-2), clause 4.4.3.1.1
"Example of Link Budget over an Existing Satellite", the report of a Newtec tool: a Ka-band forward link of a 115.2 MHz beam,
carrier 36.571 Mbaud 32APSK 9/10, gateway 7.3 m / 132 W at 28.18 GHz, terminal 2.4 m at 19.88 GHz, three columns Clear / Rain Up /
Rain Down. The document prints the whole uplink, the downlink up to the system noise, but not the downlink C/N and the margin.

What is compared:
  * the arithmetic (geometry, free-space loss, antenna gain, EIRP, C/N0, the interference combined with the noise, the system
    noise of the terminal): the attenuations of the report are fed in as printed; the uplink agrees to 0.03 dB in all three columns;
  * the weather: our own ITU-R P.618 chain (map P.837-6, as SatMaster uses) against the attenuations the report prints: rain and
    clouds agree to 0.01 dB, scintillation and gases differ by 0.1 dB (pinned below).
Known differences, conventions of the other tool, pinned with their size: its satellite keeps the carrier output constant in uplink
rain (ALC), the program works with a fixed gain; its sky noise in rain is the clear antenna noise plus the rain noise (the program
attenuates the sky part), 329 K against our 319 K, 0.14 dB of G/T.
"""
import math

import pytest

from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.domain.propagation import ItuPropagationModel
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog
from app.schemas.budget import BudgetRequest
from tests.validation.printed_weather import PrintedWeather, attenuation, case, combine_db, run_budget

SYMBOL_RATE_MBAUD = 36.571
NOISE_BANDWIDTH_DBHZ = 10 * math.log10(SYMBOL_RATE_MBAUD * 1e6)
UPLINK_GHZ, DOWNLINK_GHZ = 28.18, 19.88

# Printed uplink C/I at the carrier's operating point (clear): adjacent channel, adjacent satellite, cross-polar; HPA C/IM
UPLINK_ACI_DB, UPLINK_ASI_DB, UPLINK_XPI_DB, HPA_C_OVER_IM_DB = 31.17, 45.17, 45.17, 25.77
HPA_OUTPUT_BACKOFF_DB = 2.5

# Printed per column (Clear, Rain Up, Rain Down): uplink C/No, C/N, aggregated C/I (without the HPA C/IM), C/(N+I)
UPLINK_ROWS = {
    "Clear": dict(c_over_no=113.82, c_over_n=38.18, c_over_i=30.84, c_over_ni=24.41, attenuation=0.65),
    "Rain Up": dict(c_over_no=103.09, c_over_n=27.46, c_over_i=20.11, c_over_ni=18.48, attenuation=11.38),
    "Rain Dn": dict(c_over_no=113.82, c_over_n=38.18, c_over_i=30.84, c_over_ni=24.41, attenuation=0.65),
}
ROW_TOLERANCE_DB = 0.03


def newtec_request() -> BudgetRequest:
    def site(latitude: float, longitude: float, altitude_m: float, ghz: float, diameter: float, efficiency: float, coupling: float) -> dict[str, float]:
        return {
            "latitude_deg": latitude, "longitude_deg": longitude, "altitude_m": altitude_m, "frequency_ghz": ghz,
            "polarization_tilt_deg": 45.0,  # circular
            "antenna_diameter_m": diameter, "antenna_efficiency": efficiency, "coupling_loss_db": coupling, "mispoint_loss_db": 0.30,
            "other_losses_db": 0.0,
        }

    def density(c_over_i_db: float) -> float:
        # the printed uplink C/I are given at the carrier's flux at the saturation of the beam: the back-off per carrier is 0 dB
        return c_over_i_db + NOISE_BANDWIDTH_DBHZ

    no_interference = 300.0
    return BudgetRequest.model_validate(
        {
            "uplink": {
                "site": site(40.5, -3.5, 863.0, UPLINK_GHZ, 7.3, 0.54, 0.2),  # 0.2 dB waveguide loss
                "hpa_power_w": 132.0,
                "hpa_output_backoff_db": HPA_OUTPUT_BACKOFF_DB,
                "carriers_per_hpa": 1,
                "hpa_c_over_imo_dbhz": HPA_C_OVER_IM_DB + NOISE_BANDWIDTH_DBHZ + HPA_OUTPUT_BACKOFF_DB,
                # The report fades all its uplink interference with the carrier: adjacent channel and adjacent satellite of the
                # program do, its co-channel does not, so the cross-polar C/XPI is lumped into the adjacent satellite
                "interference": {
                    "adjacent_channel_dbhz": density(UPLINK_ACI_DB),
                    "adjacent_satellite_dbhz": density(combine_db(UPLINK_ASI_DB, UPLINK_XPI_DB)),
                    "co_channel_dbhz": no_interference,
                },
            },
            "downlink": {
                "site": site(33.883, 35.5, 690.0, DOWNLINK_GHZ, 2.4, 0.70, 0.05),
                "antenna_noise_temperature_k": 51.0 - 2.725,  # the report's 51 K includes the cosmic background
                "lnb_noise_figure_db": 1.80,
                "interference": {"adjacent_channel_dbhz": no_interference, "adjacent_satellite_dbhz": no_interference, "co_channel_dbhz": no_interference},
            },
            "satellite": {
                "longitude_deg": 47.5,
                "transponder": {
                    "sfd_reference_dbw_m2": -81.38, "g_over_t_reference_db_k": 17.05, "g_over_t_uplink_db_k": 17.05,
                    "eirp_saturation_dbw": 60.74, "bandwidth_mhz": 115.2, "carriers": 1,
                    # the carrier is at the saturation flux; its output is 8.89 dB below the beam EIRP (51.85 dBW per carrier)
                    "ibo_total_db": 0.0, "obo_total_db": 8.89,
                },
            },
            "carrier": {
                "standard": "DVB-S2", "modulation": "32APSK", "fec_rate": "9/10", "symbol_rate_msps": SYMBOL_RATE_MBAUD, "roll_off": 0.05,
                "required_es_n0_db": 16.5, "system_margin_db": 0.5,
            },
            "availability": {"overall_pct": 99.9 * 0.997, "uplink_pct": 99.9},
        }
    )


@pytest.fixture(scope="module")
def printed():
    weather = PrintedWeather(
        UPLINK_GHZ,
        uplink=(attenuation(0.65), attenuation(1.00, rain=8.98, cloud=1.39, scintillation=0.49)),
        downlink=(attenuation(0.36), attenuation(0.67, rain=2.41, cloud=0.22, scintillation=0.24)),
    )
    return run_budget(newtec_request(), weather)


class TestGeometryAndGain:
    def test_elevation_azimuth_distance_and_path_loss_of_both_legs(self, printed):
        up, down = printed.uplink_general, printed.downlink_general
        # the tool computes on a sphere, the program on WGS84: 0.02–0.05° apart
        assert up.elevation_deg == pytest.approx(20.44, abs=0.05) and up.azimuth_deg == pytest.approx(117.74, abs=0.05)
        assert down.elevation_deg == pytest.approx(48.55, abs=0.05) and down.azimuth_deg == pytest.approx(159.13, abs=0.05)
        assert up.distance_km == pytest.approx(39517.719, rel=5e-4)  # the tool uses a sphere: WGS84 differs by 0.03 %
        assert down.distance_km == pytest.approx(37178.633, rel=5e-4)
        clear = case(printed, "Clear")
        assert clear.uplink.fspl_db == pytest.approx(213.38, abs=0.02)
        assert clear.downlink.fspl_db == pytest.approx(209.82, abs=0.02)

    def test_antenna_gains_and_eirp(self, printed):
        assert printed.uplink_general.antenna_gain_dbi == pytest.approx(64.00, abs=0.02)
        assert printed.downlink_general.antenna_gain_dbi == pytest.approx(52.43, abs=0.02)
        assert case(printed, "Clear").uplink.eirp_dbw == pytest.approx(82.50, abs=0.02)  # 132 W − 2.5 dB − 0.2 dB + 64.00 dBi

    def test_the_flux_density_at_the_satellite_is_the_saturation_flux(self, printed):
        # the report: flux density −81.38 dBW/m² = saturated flux density, input back-off per carrier 0.00 dB
        assert case(printed, "Clear").uplink.ibo_per_carrier_db == pytest.approx(0.0, abs=0.03)
        assert case(printed, "Rain Up").uplink.ibo_per_carrier_db == pytest.approx(10.73, abs=0.03)  # printed 10.73 dB

    def test_the_carrier_eirp_in_clear_sky(self, printed):
        assert case(printed, "Clear").downlink.eirp_per_carrier_dbw == pytest.approx(51.85, abs=0.02)


class TestUplink:
    @pytest.mark.parametrize("name", list(UPLINK_ROWS))
    @pytest.mark.parametrize("row", ["c_over_no", "c_over_n", "c_over_ni"])
    def test_the_noise_and_the_total_agree_in_all_three_columns(self, printed, name, row):
        up = case(printed, name).uplink
        ours = {"c_over_no": up.c_over_no_dbhz, "c_over_n": up.c_over_n_db, "c_over_ni": up.c_over_ni_db}[row]
        assert ours == pytest.approx(UPLINK_ROWS[name][row], abs=ROW_TOLERANCE_DB)

    @pytest.mark.parametrize("name", list(UPLINK_ROWS))
    def test_the_aggregated_interference_agrees(self, printed, name):
        i = case(printed, name).uplink.interference
        parts = [v for v in (i.adjacent_channel_db, i.adjacent_satellite_db, i.co_channel_db, i.cross_polar_db) if v is not None]
        assert combine_db(*parts) == pytest.approx(UPLINK_ROWS[name]["c_over_i"], abs=ROW_TOLERANCE_DB)

    def test_the_total_attenuation_follows_the_p618_combination(self, printed):
        assert case(printed, "Rain Up").uplink.attenuation.total_db == pytest.approx(11.38, abs=0.01)  # 1.00 + √((8.98 + 1.39)² + 0.49²)


class TestDownlinkNoise:
    def test_the_system_noise_in_clear_sky(self, printed):
        assert case(printed, "Clear").downlink.system_noise_k == pytest.approx(202.67, abs=0.05)

    def test_in_rain_the_report_has_more_noise_it_adds_the_rain_to_the_whole_antenna_noise(self, printed):
        rain = case(printed, "Rain Dn").downlink
        # the report: 329.21 K (+2.11 dB), the program 318.7 K (+1.97 dB): the sky part of the antenna noise is attenuated here
        assert rain.system_noise_k == pytest.approx(318.7, abs=0.5)
        assert rain.system_noise_k < 329.21
        assert 10 * math.log10(329.21 / rain.system_noise_k) == pytest.approx(0.14, abs=0.03)


class TestWeather:
    """Our ITU-R P.618 chain (P.837-6) against the attenuations that the tool prints for the same stations and percentages."""

    @pytest.fixture(scope="class")
    def own(self):
        use_case = CalculateCarrierBudget(lambda _version: ItuPropagationModel(6), Dvbs2Catalog(), extended_catalog=Dvbs2xCatalog())
        return use_case.execute(newtec_request())

    def test_rain_and_clouds_agree_to_a_hundredth_of_a_db(self, own):
        up = case(own, "Rain Up").uplink.attenuation  # printed: rain 8.98, clouds 1.39
        down = case(own, "Rain Dn").downlink.attenuation  # printed: rain 2.41, clouds 0.22
        assert up.rain_db == pytest.approx(8.98, abs=0.03)
        assert up.cloud_db == pytest.approx(1.39, abs=0.03)
        assert down.rain_db == pytest.approx(2.41, abs=0.03)
        assert down.cloud_db == pytest.approx(0.22, abs=0.03)

    def test_gases_and_scintillation_differ_by_a_tenth_of_a_db(self, own):
        # printed gases 0.65 / 1.00 (uplink clear / rain) and 0.36 / 0.67 (downlink): ours are lower by 0.08–0.14 dB, scintillation
        # 0.57 and 0.28 against 0.49 and 0.24 is higher; the total in rain stays within 0.15 dB
        clear_up = case(own, "Clear").uplink.attenuation
        rain_up = case(own, "Rain Up").uplink.attenuation
        rain_down = case(own, "Rain Dn").downlink.attenuation
        assert 0.05 <= 0.65 - clear_up.gaseous_db <= 0.15
        assert 0.05 <= 1.00 - rain_up.gaseous_db <= 0.15
        assert 0.05 <= 0.67 - rain_down.gaseous_db <= 0.20
        assert 0.0 < rain_up.scintillation_db - 0.49 < 0.15
        assert abs(rain_up.total_db - 11.38) < 0.15
        assert abs(rain_down.total_db - 3.31) < 0.15
