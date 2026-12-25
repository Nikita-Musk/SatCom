"""
Check against the link budgets of an operator: Tables 13–16 of the FCC filing of SES Americom for the satellite SES-1 (file
SAT-RPL-20100120-00014, Schedule S, "Ku-band / C-band Link Budgets for 7 Typical Links" and the TV/FM budgets, public). 14 digital
links (MCPC 40/32/50 Mbit/s, SCPC 8/6 Mbit/s, 1.544 Mbit/s, 56 kbit/s; QPSK 3/4 RS and 8PSK 2/3 RS) in Ku and C band and the Ku and C
TV/FM carriers: uplink Eb/N0 and Eb/(N0+I0), downlink Eb/N0, the ASI and intermodulation interference, the total and the margin.

The filing is a simplified budget (no operating point of the transponder, a flat "rain loss", one free-space loss per band): what is
compared is the arithmetic of the program. The printed free-space loss replaces the program's own through `other_losses_db`
(the filing gives no station positions), the printed rain loss is a flat attenuation without noise rise, the transponder is at
saturation (back-off 0 dB per carrier), the interference ratios are typed as the densities that give the printed Eb/Io and C/IM, the
required Eb/(N0+I0) is typed. Result: every printed row agrees within the rounding of the filing (largest deviation 0.06 dB), all 16
budgets, including the combination of the two legs and the margin.

Misprint in the filing, recognised from its own arithmetic: the Ku MCPC 50 Mbit/s column prints the data rate 76 dB·Hz, its Eb/N0
(21.3 dB) is computed with 77 dB·Hz (50 Mbit/s).
"""
import math
from dataclasses import dataclass

import pytest

from app.schemas.budget import BudgetRequest
from tests.validation.printed_weather import PrintedWeather, attenuation, case, run_budget

# The C-band TV/FM downlink C/N is printed 15.1 dB, its own inputs give 15.0 dB (37 − 0.5 − 196.3 + 21.8 + 228.6 − 75.6): that table needs 0.12
ANALOG_TOLERANCE_DB = 0.12
READ_TOLERANCE_DB = 0.08  # the filing prints one decimal and combines already rounded values (the largest deviation found is 0.06 dB)


@dataclass(frozen=True)
class Link:
    name: str
    band: str  # "Ku" or "C"
    modulation: str
    fec: str
    # uplink as printed
    eirp_dbw: float
    rain_up_db: float
    fspl_up_db: float
    satellite_g_over_t_db_k: float
    data_rate_dbhz: float
    eb_io_up_db: float
    # downlink as printed
    satellite_eirp_dbw: float
    rain_down_db: float
    fspl_down_db: float
    receive_g_over_t_db_k: float
    eb_io_asi_db: float
    eb_im_db: float | None
    required_db: float
    # results as printed
    eb_no_up_db: float
    eb_no_io_up_db: float
    eb_no_down_db: float
    eb_no_io_down_db: float
    total_db: float
    margin_db: float


KU = dict(band="Ku", rain_up_db=2.0, fspl_up_db=207.5, satellite_g_over_t_db_k=3.0, rain_down_db=3.0, fspl_down_db=206.3)
C = dict(band="C", rain_up_db=1.0, fspl_up_db=200.1, satellite_g_over_t_db_k=-2.0, rain_down_db=0.5, fspl_down_db=196.3)

LINKS = [
    # Table 13, Ku band
    Link("Ku MCPC 40 Mbit/s", **KU, modulation="QPSK", fec="3/4", eirp_dbw=76.2, data_rate_dbhz=76.0, eb_io_up_db=18.0, satellite_eirp_dbw=49.4,
         receive_g_over_t_db_k=17.1, eb_io_asi_db=13.6, eb_im_db=None, required_db=5.4,
         eb_no_up_db=22.3, eb_no_io_up_db=16.6, eb_no_down_db=9.8, eb_no_io_down_db=8.3, total_db=7.7, margin_db=2.3),
    Link("Ku MCPC 32 Mbit/s", **KU, modulation="QPSK", fec="3/4", eirp_dbw=76.2, data_rate_dbhz=75.0, eb_io_up_db=18.0, satellite_eirp_dbw=49.4,
         receive_g_over_t_db_k=17.1, eb_io_asi_db=13.6, eb_im_db=None, required_db=5.4,
         eb_no_up_db=23.3, eb_no_io_up_db=16.9, eb_no_down_db=10.8, eb_no_io_down_db=9.0, total_db=8.3, margin_db=2.9),
    Link("Ku SCPC 8 Mbit/s", **KU, modulation="QPSK", fec="3/4", eirp_dbw=60.8, data_rate_dbhz=69.0, eb_io_up_db=16.0, satellite_eirp_dbw=35.7,
         receive_g_over_t_db_k=25.6, eb_io_asi_db=13.6, eb_im_db=16.6, required_db=5.4,
         eb_no_up_db=13.9, eb_no_io_up_db=11.8, eb_no_down_db=11.6, eb_no_io_down_db=8.7, total_db=7.0, margin_db=1.6),
    Link("Ku SCPC 6 Mbit/s", **KU, modulation="QPSK", fec="3/4", eirp_dbw=60.8, data_rate_dbhz=67.6, eb_io_up_db=16.0, satellite_eirp_dbw=34.3,
         receive_g_over_t_db_k=25.6, eb_io_asi_db=13.6, eb_im_db=16.6, required_db=5.4,
         eb_no_up_db=15.3, eb_no_io_up_db=12.6, eb_no_down_db=11.6, eb_no_io_down_db=8.7, total_db=7.2, margin_db=1.8),
    Link("Ku 56 kbit/s", **KU, modulation="QPSK", fec="3/4", eirp_dbw=43.6, data_rate_dbhz=47.5, eb_io_up_db=16.0, satellite_eirp_dbw=18.5,
         receive_g_over_t_db_k=19.6, eb_io_asi_db=13.6, eb_im_db=16.6, required_db=5.4,
         eb_no_up_db=18.2, eb_no_io_up_db=14.0, eb_no_down_db=9.9, eb_no_io_down_db=7.7, total_db=6.8, margin_db=1.4),
    Link("Ku 1.544 Mbit/s", **KU, modulation="QPSK", fec="3/4", eirp_dbw=53.6, data_rate_dbhz=61.9, eb_io_up_db=16.0, satellite_eirp_dbw=28.5,
         receive_g_over_t_db_k=25.6, eb_io_asi_db=13.6, eb_im_db=16.6, required_db=5.4,
         eb_no_up_db=13.8, eb_no_io_up_db=11.8, eb_no_down_db=11.5, eb_no_io_down_db=8.7, total_db=6.9, margin_db=1.5),
    Link("Ku MCPC 50 Mbit/s 8PSK", **KU, modulation="8PSK", fec="2/3", eirp_dbw=76.2, data_rate_dbhz=77.0, eb_io_up_db=18.0, satellite_eirp_dbw=49.4,
         receive_g_over_t_db_k=25.6, eb_io_asi_db=12.3, eb_im_db=None, required_db=7.2,
         eb_no_up_db=21.3, eb_no_io_up_db=16.3, eb_no_down_db=17.3, eb_no_io_down_db=11.1, total_db=10.0, margin_db=2.8),
    # Table 14, C band
    Link("C MCPC 40 Mbit/s", **C, modulation="QPSK", fec="3/4", eirp_dbw=77.8, data_rate_dbhz=76.0, eb_io_up_db=18.0, satellite_eirp_dbw=37.0,
         receive_g_over_t_db_k=21.8, eb_io_asi_db=14.6, eb_im_db=None, required_db=5.4,
         eb_no_up_db=27.3, eb_no_io_up_db=17.5, eb_no_down_db=14.6, eb_no_io_down_db=11.6, total_db=10.6, margin_db=5.2),
    Link("C MCPC 32 Mbit/s", **C, modulation="QPSK", fec="3/4", eirp_dbw=72.7, data_rate_dbhz=75.0, eb_io_up_db=18.0, satellite_eirp_dbw=37.0,
         receive_g_over_t_db_k=21.8, eb_io_asi_db=14.6, eb_im_db=None, required_db=5.4,
         eb_no_up_db=23.2, eb_no_io_up_db=16.9, eb_no_down_db=15.6, eb_no_io_down_db=12.1, total_db=10.8, margin_db=5.4),
    Link("C SCPC 8 Mbit/s (9.6 dBW)", **C, modulation="QPSK", fec="3/4", eirp_dbw=62.3, data_rate_dbhz=69.0, eb_io_up_db=18.0, satellite_eirp_dbw=25.8,
         receive_g_over_t_db_k=21.8, eb_io_asi_db=14.6, eb_im_db=16.6, required_db=5.4,
         eb_no_up_db=18.8, eb_no_io_up_db=15.4, eb_no_down_db=10.4, eb_no_io_down_db=8.3, total_db=7.5, margin_db=2.1),
    Link("C SCPC 8 Mbit/s (12 dBW)", **C, modulation="QPSK", fec="3/4", eirp_dbw=64.2, data_rate_dbhz=69.0, eb_io_up_db=16.0, satellite_eirp_dbw=25.8,
         receive_g_over_t_db_k=21.8, eb_io_asi_db=14.6, eb_im_db=16.6, required_db=5.4,
         eb_no_up_db=20.7, eb_no_io_up_db=14.7, eb_no_down_db=10.4, eb_no_io_down_db=8.3, total_db=7.4, margin_db=2.0),
    Link("C 56 kbit/s", **C, modulation="QPSK", fec="3/4", eirp_dbw=43.3, data_rate_dbhz=47.5, eb_io_up_db=16.0, satellite_eirp_dbw=6.8,
         receive_g_over_t_db_k=21.8, eb_io_asi_db=14.6, eb_im_db=16.6, required_db=5.4,
         eb_no_up_db=21.3, eb_no_io_up_db=14.9, eb_no_down_db=12.9, eb_no_io_down_db=9.7, total_db=8.5, margin_db=3.1),
    Link("C 1.544 Mbit/s", **C, modulation="QPSK", fec="3/4", eirp_dbw=58.5, data_rate_dbhz=61.9, eb_io_up_db=16.0, satellite_eirp_dbw=22.0,
         receive_g_over_t_db_k=21.8, eb_io_asi_db=14.6, eb_im_db=16.6, required_db=5.4,
         eb_no_up_db=22.1, eb_no_io_up_db=15.0, eb_no_down_db=13.7, eb_no_io_down_db=10.0, total_db=8.9, margin_db=3.5),
    Link("C MCPC 50 Mbit/s 8PSK", **C, modulation="8PSK", fec="2/3", eirp_dbw=77.8, data_rate_dbhz=77.0, eb_io_up_db=16.35, satellite_eirp_dbw=37.0,
         receive_g_over_t_db_k=21.8, eb_io_asi_db=13.3, eb_im_db=None, required_db=7.2,
         eb_no_up_db=26.3, eb_no_io_up_db=15.9, eb_no_down_db=13.6, eb_no_io_down_db=10.5, total_db=9.4, margin_db=2.2),
]

SATELLITE_LONGITUDE_DEG = -101.0
FREQUENCY_GHZ = {"Ku": (14.25, 11.95), "C": (6.175, 3.95)}


def request_for(link: Link, other_losses_db: tuple[float, float] = (0.0, 0.0), sfd_dbw_m2: float = -85.0, eta_db: float = 0.0) -> BudgetRequest:
    up_ghz, down_ghz = FREQUENCY_GHZ[link.band]
    receive_gain_dbi = 40.0
    system_noise_k = 10 ** ((receive_gain_dbi - link.receive_g_over_t_db_k) / 10)

    def site(latitude: float, longitude: float, ghz: float, other: float) -> dict[str, float]:
        return {
            "latitude_deg": latitude, "longitude_deg": longitude, "altitude_m": 0.0, "frequency_ghz": ghz, "polarization_tilt_deg": 45.0,
            "antenna_diameter_m": 3.0, "antenna_efficiency": 0.65, "coupling_loss_db": 0.0, "mispoint_loss_db": 0.0, "other_losses_db": other,
        }

    none = 300.0  # no interference of this kind (dB·Hz)
    uplink_site = site(35.0, -100.0, up_ghz, other_losses_db[0])
    downlink_site = {**site(40.0, -95.0, down_ghz, other_losses_db[1]), "antenna_gain_dbi": receive_gain_dbi}
    transponder: dict = {
        "sfd_reference_dbw_m2": sfd_dbw_m2, "g_over_t_reference_db_k": link.satellite_g_over_t_db_k, "g_over_t_uplink_db_k": link.satellite_g_over_t_db_k,
        "eirp_saturation_dbw": link.satellite_eirp_dbw, "bandwidth_mhz": 108.0, "carriers": 1, "ibo_total_db": 0.0, "obo_total_db": 0.0,
        # у одной несущей в заявке SES интермодуляции нет (в отличие от AUTO SatMaster)
        "c_over_im_for_lone_carrier": False,
    }
    if link.eb_im_db is not None:
        transponder.update(carriers=2, c_over_im_db=link.eb_im_db + eta_db)
    return BudgetRequest.model_validate(
        {
            "uplink": {
                "site": uplink_site, "eirp_dbw": link.eirp_dbw, "hpa_c_over_imo_dbhz": 300.0, "carriers_per_hpa": 1, "hpa_output_backoff_db": 0.0,
                # C/Io of the carrier = Eb/Io + the data rate
                "interference": {
                    "adjacent_satellite_dbhz": link.eb_io_up_db + link.data_rate_dbhz, "adjacent_channel_dbhz": none, "co_channel_dbhz": none,
                },
            },
            "downlink": {
                "site": downlink_site,
                # the printed G/T: the typed gain and a system noise temperature that gives it (no feed loss, no LNB of its own)
                "antenna_noise_temperature_k": system_noise_k - 2.725, "lnb_temperature_k": 0.0,
                "interference": {
                    "adjacent_satellite_dbhz": link.eb_io_asi_db + link.data_rate_dbhz, "adjacent_channel_dbhz": none, "co_channel_dbhz": none,
                },
            },
            "satellite": {"longitude_deg": SATELLITE_LONGITUDE_DEG, "transponder": transponder},
            "carrier": {
                "standard": "DVB-S2", "modulation": link.modulation, "fec_rate": link.fec,
                "information_rate_mbps": 10 ** (link.data_rate_dbhz / 10) / 1e6, "required_eb_n0_db": link.required_db, "system_margin_db": 0.0,
            },
            "availability": {"overall_pct": 99.5, "uplink_pct": 99.75},
        }
    )


def weather_for(link: Link) -> PrintedWeather:
    # The filing's rain losses are flat losses: the same in every case and without a rise of the sky noise
    up, down = attenuation(gas=link.rain_up_db), attenuation(gas=link.rain_down_db)
    return PrintedWeather(FREQUENCY_GHZ[link.band][0], uplink=(up, up), downlink=(down, down))


def evaluate(link: Link):
    """The budget of the link: a first run gives what depends on the geometry, the second has the printed free-space loss."""
    weather = weather_for(link)
    first = run_budget(request_for(link), weather)
    clear = case(first, "Clear")
    other = (link.fspl_up_db - clear.uplink.fspl_db, link.fspl_down_db - clear.downlink.fspl_db)
    # the carrier sits at the saturation flux density: the SFD that puts the saturating EIRP at the printed EIRP
    shift = link.eirp_dbw - (first.saturation.uplink_eirp_for_saturation_dbw + other[0])
    eta_db = 10 * math.log10(first.derived.spectral_efficiency)
    return run_budget(request_for(link, other, sfd_dbw_m2=-85.0 + shift, eta_db=eta_db), weather), first, other


@pytest.fixture(scope="module")
def results():
    return {link.name: evaluate(link) for link in LINKS}


@pytest.mark.parametrize("link", LINKS, ids=lambda link: link.name)
class TestDigitalLinks:
    def test_the_printed_free_space_loss_is_a_plausible_slant_range(self, results, link):
        _, first, other = results[link.name]
        # the filing has no station positions: its loss must not be far from what a station inside the beam gets
        assert abs(other[0]) < 1.5 and abs(other[1]) < 1.5

    def test_the_carrier_is_at_saturation(self, results, link):
        response, _, _ = results[link.name]
        clear = case(response, "Clear")
        assert clear.uplink.ibo_per_carrier_db == pytest.approx(0.0, abs=0.01)
        assert clear.downlink.eirp_per_carrier_dbw == pytest.approx(link.satellite_eirp_dbw, abs=0.01)

    def test_the_uplink_eb_over_n0_and_with_interference(self, results, link):
        response, _, _ = results[link.name]
        up = case(response, "Clear").uplink
        assert up.c_over_no_dbhz - link.data_rate_dbhz == pytest.approx(link.eb_no_up_db, abs=READ_TOLERANCE_DB)
        assert up.eb_over_nio_db == pytest.approx(link.eb_no_io_up_db, abs=READ_TOLERANCE_DB)

    def test_the_downlink_eb_over_n0_and_with_interference(self, results, link):
        response, _, _ = results[link.name]
        down = case(response, "Clear").downlink
        assert down.c_over_no_dbhz - link.data_rate_dbhz == pytest.approx(link.eb_no_down_db, abs=READ_TOLERANCE_DB)
        assert down.eb_over_nio_db == pytest.approx(link.eb_no_io_down_db, abs=READ_TOLERANCE_DB)

    def test_the_total_and_the_margin(self, results, link):
        response, _, _ = results[link.name]
        end = case(response, "Clear").end_to_end
        assert end.eb_over_nio_db == pytest.approx(link.total_db, abs=READ_TOLERANCE_DB)
        assert end.excess_margin_db == pytest.approx(link.margin_db, abs=READ_TOLERANCE_DB)


# Tables 15 and 16: the TV/FM carriers of 36 MHz (75.6 dB·Hz), required C/N 11 dB; printed: C/N uplink, C/N downlink, C/I (ASI), total, margin
@dataclass(frozen=True)
class AnalogLink:
    name: str
    band: str
    eirp_dbw: float
    rain_up_db: float
    fspl_up_db: float
    satellite_g_over_t_db_k: float
    satellite_eirp_dbw: float
    rain_down_db: float
    fspl_down_db: float
    receive_g_over_t_db_k: float
    asi_db: float
    cn_up_db: float
    cn_down_db: float
    total_db: float
    margin_db: float


TV_FM = [
    AnalogLink("Ku TV/FM", "Ku", 78.2, 2.0, 207.5, 3.0, 49.4, 3.0, 206.3, 19.6, 18.0, 24.7, 12.7, 11.4, 0.4),
    AnalogLink("C TV/FM", "C", 77.7, 1.0, 200.1, -3.0, 37.0, 0.5, 196.3, 21.8, 16.0, 26.6, 15.1, 12.3, 1.3),
]


@pytest.mark.parametrize("link", TV_FM, ids=lambda link: link.name)
def test_the_tv_fm_carriers(link):
    gain = 40.0
    system_noise_k = 10 ** ((gain - link.receive_g_over_t_db_k) / 10)
    up_ghz, down_ghz = FREQUENCY_GHZ[link.band]
    noise_dbhz = 75.6

    def build(other=(0.0, 0.0), sfd=-85.0):
        def site(lat, lon, ghz, other_loss):
            return {
                "latitude_deg": lat, "longitude_deg": lon, "altitude_m": 0.0, "frequency_ghz": ghz, "polarization_tilt_deg": 45.0,
                "antenna_diameter_m": 3.0, "antenna_efficiency": 0.65, "coupling_loss_db": 0.0, "mispoint_loss_db": 0.0, "other_losses_db": other_loss,
            }

        return BudgetRequest.model_validate(
            {
                "uplink": {
                    "site": site(35.0, -100.0, up_ghz, other[0]), "eirp_dbw": link.eirp_dbw, "hpa_c_over_imo_dbhz": 300.0, "carriers_per_hpa": 1,
                    "hpa_output_backoff_db": 0.0,
                    "interference": {"adjacent_satellite_dbhz": 300.0, "adjacent_channel_dbhz": 300.0, "co_channel_dbhz": 300.0},
                },
                "downlink": {
                    "site": {**site(40.0, -95.0, down_ghz, other[1]), "antenna_gain_dbi": gain},
                    "antenna_noise_temperature_k": system_noise_k - 2.725, "lnb_temperature_k": 0.0,
                    # C/I (ASI) is a ratio in the carrier bandwidth: the density that gives it at saturation
                    "interference": {"adjacent_satellite_dbhz": link.asi_db + noise_dbhz, "adjacent_channel_dbhz": 300.0, "co_channel_dbhz": 300.0},
                },
                "satellite": {
                    "longitude_deg": SATELLITE_LONGITUDE_DEG,
                    "transponder": {
                        "sfd_reference_dbw_m2": sfd, "g_over_t_reference_db_k": link.satellite_g_over_t_db_k, "g_over_t_uplink_db_k": link.satellite_g_over_t_db_k,
                        "eirp_saturation_dbw": link.satellite_eirp_dbw, "bandwidth_mhz": 108.0, "carriers": 1, "ibo_total_db": 0.0, "obo_total_db": 0.0,
                        "c_over_im_for_lone_carrier": False,
                    },
                },
                # an FM carrier: the noise bandwidth is the 36 MHz of the filing, the threshold is its C/N of 11 dB
                "carrier": {
                    "standard": "DVB-S2", "modulation": "QPSK", "fec_rate": "3/4", "symbol_rate_msps": 10 ** (noise_dbhz / 10) / 1e6,
                    "required_es_n0_db": 11.0, "system_margin_db": 0.0,
                },
                "availability": {"overall_pct": 99.5, "uplink_pct": 99.75},
            }
        )

    up, down = attenuation(gas=link.rain_up_db), attenuation(gas=link.rain_down_db)
    weather = PrintedWeather(up_ghz, uplink=(up, up), downlink=(down, down))
    first = run_budget(build(), weather)
    clear = case(first, "Clear")
    other = (link.fspl_up_db - clear.uplink.fspl_db, link.fspl_down_db - clear.downlink.fspl_db)
    shift = link.eirp_dbw - (first.saturation.uplink_eirp_for_saturation_dbw + other[0])
    final = case(run_budget(build(other, -85.0 + shift), weather), "Clear")
    assert final.uplink.c_over_n_db == pytest.approx(link.cn_up_db, abs=ANALOG_TOLERANCE_DB)
    assert final.downlink.c_over_n_db == pytest.approx(link.cn_down_db, abs=ANALOG_TOLERANCE_DB)
    assert final.end_to_end.c_over_ni_db == pytest.approx(link.total_db, abs=ANALOG_TOLERANCE_DB)
    assert final.end_to_end.excess_margin_db == pytest.approx(link.margin_db, abs=ANALOG_TOLERANCE_DB)
