"""
Check against a complete published link budget: ETSI TR 102 376-1 V1.2.1 (2015-11), clause 7.2.5, figure 33 "Example DSNG link
budget" (public document). A DSNG terminal and a receive station through a 36 MHz Ku-band transponder with four equal carriers,
QPSK 1/2, symbol rate 7.2 Mbaud, availability 99.9 %, three columns: clear sky, uplink rain, downlink rain.

The attenuations of the figure are fed in as printed (see `printed_weather.py`), so what is compared is the arithmetic of the
budget: geometry, free-space loss, EIRP, G/T, C/N of both legs, the interference combined with the noise, the margin.
Result: every row of the clear sky and every row of both legs agrees to 0.02 dB. Two differences remain and both are conventions
of the ETSI spreadsheet, not errors of either side; they are pinned here with their size:
  * the intermodulation of the transponder: the figure lowers its C/I one for one with the uplink fade (the other carriers do
    not fade), the program keeps it constant as SatMaster does (reports of the owner: C/IM constant in all three cases) unless the
    option `c_over_im_falls_with_fade` is on, then the figure is reproduced;
  * the sky noise in rain: the figure adds the rain noise to the whole antenna noise; the program attenuates the sky part. The
    figure corresponds to a rain radiating temperature of about 315 K, the program takes 286 K from the climate of the station.
The rain attenuations of the figure (7.60 and 9.81 dB) are not those of ITU-R P.618 for the percentages printed beside them
(the ITU's own example for a station at 41.9N 12.49E gives 2.7 dB of rain at 0.1 %): they are used as printed.
"""
import math

import pytest

from app.application.satmaster_report import ReportRainModel
from app.schemas.budget import BudgetRequest
from tests.validation.printed_weather import PrintedWeather, attenuation, case, combine_db, run_budget

SYMBOL_RATE_MBAUD = 7.2
NOISE_BANDWIDTH_DBHZ = 10 * math.log10(SYMBOL_RATE_MBAUD * 1e6)
INFORMATION_RATE_KBPS = 7157.0  # the figure: 7200 kbaud · 2 bit · 1/2 · 0.994 (BCH)
UPLINK_GHZ, DOWNLINK_GHZ = 14.25, 11.75
UPLINK_RAIN_DB, DOWNLINK_RAIN_DB = 7.60, 9.81

# The printed back-off per carrier is used to turn the printed C/I values into the densities of the program
IBO_PER_CARRIER_DB, OBO_PER_CARRIER_DB = 14.05, 9.45

# Printed C/I (dB): uplink co-channel and out-of-band emissions; downlink co-channel and adjacent channel; "other interferences"
UPLINK_CO_CHANNEL_DB, UPLINK_OUT_OF_BAND_DB = 24.84, 25.00
DOWNLINK_CO_CHANNEL_DB, DOWNLINK_ADJACENT_DB, OTHER_DB = 24.84, 21.90, 11.87
TRANSPONDER_C_OVER_IM_DB = 17.97

# The printed columns: (name, uplink IBO/carrier, C/N up, C/(N+I) up, OBO/carrier, G/T, C/N down, total C/(N+I) with other, margin)
CLEAR = dict(ibo=14.05, up_cn=21.45, up_cni=18.66, obo=9.45, gt=25.00, down_cn=19.54, total=9.38, margin=7.01)
RAIN_UP = dict(ibo=21.65, up_cn=13.85, up_cni=11.06, obo=17.05, gt=25.00, down_cn=11.93, total=5.10, margin=2.73)
RAIN_DOWN = dict(ibo=14.05, up_cn=21.45, up_cni=18.66, obo=9.45, gt=21.06, down_cn=5.78, total=4.33, margin=1.96)

ROW_TOLERANCE_DB = 0.02
TOTAL_TOLERANCE_DB = 0.04  # a total combines a dozen printed values, each rounded to 0.01 dB


def etsi_request(rain_temperature_k: float | None = None, im_falls_with_fade: bool = False) -> BudgetRequest:
    """Figure 33 as the request of the program; the interference is typed as the densities that give the printed C/I values."""

    def density(c_over_i_db: float, back_off_db: float) -> float:
        return c_over_i_db + back_off_db + NOISE_BANDWIDTH_DBHZ

    # Behaviour decides the category: the uplink interference of the figure fades with the carrier (adjacent channel / adjacent
    # satellite of the program), its downlink interference stays (the co-channel of the program, constant in the cases)
    downlink_constant = combine_db(DOWNLINK_CO_CHANNEL_DB, DOWNLINK_ADJACENT_DB, OTHER_DB)
    no_interference = 300.0

    def site(latitude: float, longitude: float, ghz: float, diameter: float, coupling: float) -> dict[str, float]:
        return {
            "latitude_deg": latitude, "longitude_deg": longitude, "altitude_m": 100.0, "frequency_ghz": ghz,
            "polarization_tilt_deg": 0.0,  # the figure: worst case, linear horizontal
            "antenna_diameter_m": diameter, "antenna_efficiency": 0.65, "coupling_loss_db": coupling, "mispoint_loss_db": 0.5,
            "other_losses_db": 0.0,
        }

    downlink: dict = {
        "site": site(40.41, -3.69, DOWNLINK_GHZ, 2.41, 0.5),
        # The figure's antenna noise 45 K includes the cosmic background, the program adds it itself: 45 − 2.725
        "antenna_noise_temperature_k": 45.0 - 2.725,
        "lnb_temperature_k": 90.0,
        "interference": {
            "co_channel_dbhz": density(downlink_constant, OBO_PER_CARRIER_DB),
            "adjacent_channel_dbhz": no_interference,
            "adjacent_satellite_dbhz": no_interference,
        },
    }
    if rain_temperature_k is not None:
        downlink["mean_radiating_temperature_k"] = rain_temperature_k
    return BudgetRequest.model_validate(
        {
            "uplink": {
                "site": site(41.88, 12.50, UPLINK_GHZ, 0.77, 0.0),
                "eirp_dbw": 63.80,  # 700 W HPA, 4 dB losses, 39.35 dBi antenna
                "interference": {
                    "adjacent_satellite_dbhz": density(UPLINK_CO_CHANNEL_DB, IBO_PER_CARRIER_DB),
                    "adjacent_channel_dbhz": density(UPLINK_OUT_OF_BAND_DB, IBO_PER_CARRIER_DB),
                    "co_channel_dbhz": no_interference,
                },
                "hpa_c_over_imo_dbhz": 300.0,
                "carriers_per_hpa": 1,
                "hpa_output_backoff_db": 0.0,
            },
            "downlink": downlink,
            "satellite": {
                "longitude_deg": 0.0,
                "transponder": {
                    "sfd_reference_dbw_m2": -85.5, "g_over_t_reference_db_k": 5.5, "g_over_t_uplink_db_k": 5.5,
                    "eirp_saturation_dbw": 50.0, "bandwidth_mhz": 36.0, "carriers": 4,
                    # the figure: total IBO 8 dB, total OBO 3.4 dB (14.05 and 9.45 dB per carrier)
                    "ibo_total_db": 8.03, "obo_total_db": 3.43, "c_over_im_db": TRANSPONDER_C_OVER_IM_DB,
                    "c_over_im_falls_with_fade": im_falls_with_fade,
                },
            },
            "carrier": {
                "standard": "DVB-S2", "modulation": "QPSK", "fec_rate": "1/2", "symbol_rate_msps": SYMBOL_RATE_MBAUD, "spacing_factor": 1.25,
                # Eb/N0 1.90 dB of the figure as Es/N0 with the figure's own 7157 kbit/s
                "required_es_n0_db": 1.90 + 10 * math.log10(INFORMATION_RATE_KBPS / (SYMBOL_RATE_MBAUD * 1000)),
                "system_margin_db": 0.5,
            },
            "availability": {"overall_pct": 99.9, "uplink_pct": 99.901},
        }
    )


def etsi_weather() -> PrintedWeather:
    return PrintedWeather(
        UPLINK_GHZ,
        uplink=(attenuation(0.30), attenuation(0.30, rain=UPLINK_RAIN_DB)),
        downlink=(attenuation(0.20), attenuation(0.20, rain=DOWNLINK_RAIN_DB)),
    )


@pytest.fixture(scope="module")
def response():
    return run_budget(etsi_request(), etsi_weather())


def rows(case_result):
    up, down, end = case_result.uplink, case_result.downlink, case_result.end_to_end
    return dict(
        ibo=up.ibo_per_carrier_db, up_cn=up.c_over_n_db, up_cni=up.c_over_ni_db, obo=down.obo_per_carrier_db, gt=down.g_over_t_db_k,
        down_cn=down.c_over_n_db, total=end.c_over_ni_db, margin=end.excess_margin_db,
    )


class TestGeometryAndPath:
    def test_the_free_space_loss_of_both_legs(self, response):
        clear = case(response, "Clear")
        assert clear.uplink.fspl_db == pytest.approx(207.07, abs=ROW_TOLERANCE_DB)
        assert clear.downlink.fspl_db == pytest.approx(205.34, abs=ROW_TOLERANCE_DB)

    def test_the_antenna_gains_and_the_system_noise_of_the_receive_station(self, response):
        # figure: 0.77 m → 39.35 dBi, 2.41 m → 47.59 dBi, T = 45/Lc + 290(1 − 1/Lc) + 90 = 161.64 K
        clear = case(response, "Clear")
        assert response.uplink_general.antenna_gain_dbi == pytest.approx(39.35, abs=ROW_TOLERANCE_DB)
        assert response.downlink_general.antenna_gain_dbi == pytest.approx(47.59, abs=ROW_TOLERANCE_DB)
        assert clear.downlink.system_noise_k == pytest.approx(161.64, abs=0.05)


class TestClearSky:
    @pytest.mark.parametrize("row", list(CLEAR))
    def test_every_row_agrees_to_two_hundredths_of_a_db(self, response, row):
        assert rows(case(response, "Clear"))[row] == pytest.approx(CLEAR[row], abs=ROW_TOLERANCE_DB)


class TestRain:
    @pytest.mark.parametrize("row", ["ibo", "up_cn", "up_cni", "obo", "gt", "down_cn"])
    def test_the_legs_in_uplink_rain_agree(self, response, row):
        assert rows(case(response, "Rain Up"))[row] == pytest.approx(RAIN_UP[row], abs=ROW_TOLERANCE_DB)

    @pytest.mark.parametrize("row", ["ibo", "up_cn", "up_cni", "obo"])
    def test_the_uplink_and_the_back_off_in_downlink_rain_agree(self, response, row):
        assert rows(case(response, "Rain Dn"))[row] == pytest.approx(RAIN_DOWN[row], abs=ROW_TOLERANCE_DB)


class TestKnownDifferences:
    def test_in_uplink_rain_the_figure_lowers_the_intermodulation_with_the_fade_the_program_keeps_it_unless_asked(self, response):
        rain = case(response, "Rain Up")
        end = rain.end_to_end
        assert rain.downlink.interference.intermodulation_db == pytest.approx(TRANSPONDER_C_OVER_IM_DB)  # constant, as in SatMaster
        # by default the result is better than the figure by the size of that rule (1.24 dB here) ...
        assert end.c_over_ni_db - RAIN_UP["total"] == pytest.approx(1.24, abs=0.03)
        # ... and with the option "C/IM falls with the fade" the program reproduces the printed total and margin
        falling = case(run_budget(etsi_request(im_falls_with_fade=True), etsi_weather()), "Rain Up")
        assert falling.downlink.interference.intermodulation_db == pytest.approx(TRANSPONDER_C_OVER_IM_DB - UPLINK_RAIN_DB, abs=0.02)
        assert falling.end_to_end.c_over_ni_db == pytest.approx(RAIN_UP["total"], abs=TOTAL_TOLERANCE_DB)
        assert falling.end_to_end.excess_margin_db == pytest.approx(RAIN_UP["margin"], abs=TOTAL_TOLERANCE_DB)

    def test_in_downlink_rain_the_figure_has_more_sky_noise_it_corresponds_to_a_rain_temperature_of_315_k(self, response):
        own = case(response, "Rain Dn").downlink
        # the program: G/T 21.33 dB (rain temperature 286 K from the climate), the figure 21.06 dB: 0.27 dB, the same in C/N
        assert own.g_over_t_db_k - RAIN_DOWN["gt"] == pytest.approx(0.27, abs=0.02)
        assert own.c_over_n_db - RAIN_DOWN["down_cn"] == pytest.approx(own.g_over_t_db_k - RAIN_DOWN["gt"], abs=0.03)
        # with the rain temperature of the figure every row of the column agrees
        matched = case(run_budget(etsi_request(rain_temperature_k=315.3), etsi_weather()), "Rain Dn")
        assert matched.downlink.g_over_t_db_k == pytest.approx(RAIN_DOWN["gt"], abs=ROW_TOLERANCE_DB)
        assert matched.downlink.c_over_n_db == pytest.approx(RAIN_DOWN["down_cn"], abs=0.03)  # the printed 25.00 − 3.94 and 5.78 differ by 0.01 themselves
        assert matched.end_to_end.c_over_ni_db == pytest.approx(RAIN_DOWN["total"], abs=TOTAL_TOLERANCE_DB)
        assert matched.end_to_end.excess_margin_db == pytest.approx(RAIN_DOWN["margin"], abs=TOTAL_TOLERANCE_DB)

    def test_the_rain_of_the_figure_is_not_the_rain_of_itu_r_p618(self):
        # R0.01 of the figure: 41 and 18.7 mm/h, unavailability 0.099 % (uplink) and 0.001 % (downlink)
        rain_rates = {(41.88, 12.50): 41.0, (40.41, -3.69): 18.7}
        itu = run_budget(etsi_request(), ReportRainModel(7, rain_rates))
        assert case(itu, "Rain Up").uplink.attenuation.rain_db < 4.0 < UPLINK_RAIN_DB
        assert case(itu, "Rain Dn").downlink.attenuation.rain_db < DOWNLINK_RAIN_DB - 1.5
