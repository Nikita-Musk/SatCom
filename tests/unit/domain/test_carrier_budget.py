import math

import pytest

from app.calculations.constants import COSMIC_BACKGROUND_K as COSMIC
from app.calculations.constants import MEAN_RADIATING_TEMPERATURE_K as MEAN
from app.calculations.noise import calculate_rain_mean_radiating_temperature_k
from app.domain.antenna import Antenna
from app.domain.carrier_budget import (
    AvailabilityTarget,
    CarrierBudget,
    CarrierSpec,
    DownlinkSpec,
    InterferenceDensities,
    StationSite,
    TransponderSpec,
    UplinkSpec,
)
from app.domain.earth_station import GroundLocation
from app.domain.propagation import PathLoss
from app.domain.units import Distance, Frequency
from app.domain.waveform import Dvbs2Catalog

C = 299792458.0
K = 228.6


def comb(*values):
    return -10 * math.log10(sum(10 ** (-v / 10) for v in values))


class StepPropagation:
    """
    Weather with a simple dependence on the unavailability p (%): rain = a·(0.1/p)^0.5 dB.
    Gases are fixed. Everything is combined as in ITU-R P.618: A_G + sqrt((A_R + A_C)^2 + A_S^2).
    """

    GAS_CLEAR = 0.10
    GAS_FADED = 0.12
    CLOUD = 0.30
    SCINTILLATION = 0.20

    def __init__(self, rain_at_0_1_percent_up=2.0, rain_at_0_1_percent_down=3.0, surface_k=290.0):
        self.rain_up = rain_at_0_1_percent_up
        self.rain_down = rain_at_0_1_percent_down
        self.surface_k = surface_k

    def path_loss(self, frequency, geometry, site, conditions, antenna):
        p = 100.0 - conditions.availability_pct
        scale = self.rain_up if frequency.ghz > 13 else self.rain_down
        rain = scale * math.sqrt(0.1 / p)
        total = self.GAS_FADED + math.hypot(rain + self.CLOUD, self.SCINTILLATION)
        return PathLoss(0.0, self.GAS_FADED, rain, total, self.CLOUD, self.SCINTILLATION)

    def clear_sky_loss(self, frequency, geometry, site, conditions, antenna):
        return PathLoss(0.0, self.GAS_CLEAR, 0.0, self.GAS_CLEAR)

    def surface_temperature_k(self, site):
        return self.surface_k

    def rain_cross_polar_discrimination_db(self, frequency, geometry, conditions, rain_attenuation_db):
        return math.inf if rain_attenuation_db <= 0 else 45.0 - 3.0 * rain_attenuation_db


LOCATION = GroundLocation(0.0, 51.5, Distance(0.0))  # под спутником: угол места 90°, дальность 35786 км
DENSITIES = InterferenceDensities(142.0, 120.0, 125.0)
CARRIER = CarrierSpec(Dvbs2Catalog().get("QPSK", "3/4"), 20e6, 0.0, 0.20, 1.3, 10e3, 0.5, 1.0)


def make_budget(propagation=None, availability=None, carrier=CARRIER, power_control=0.0, **uplink_kw):
    up_site = StationSite(LOCATION, Frequency.from_ghz(14), Antenna(Distance(3.0), 0.65), 45.0, None, 0.5, 0.4, 0.0)
    down_site = StationSite(LOCATION, Frequency.from_ghz(12), Antenna(Distance(1.8), 0.65), 45.0, None, 0.3, 0.2, 0.0)
    return CarrierBudget(
        UplinkSpec(up_site, DENSITIES, 140.0, power_control_db=power_control, **uplink_kw),
        DownlinkSpec(down_site, DENSITIES, 40.0, lnb_noise_figure_db=1.0),
        51.5,
        TransponderSpec(-85.0, 0.0, 3.0, 50.0, Frequency.from_mhz(36), 3.0, 20.0, 4.5),
        carrier,
        availability or AvailabilityTarget(99.5, 99.8),
        propagation or StepPropagation(),
    )


EIRP_UP = 66.0


@pytest.fixture
def budget():
    return make_budget()


@pytest.fixture
def result(budget):
    return budget.evaluate(EIRP_UP, 0.2)


class TestCarrierSpec:
    def test_rates_and_bandwidths(self):
        eta = Dvbs2Catalog().get("QPSK", "3/4").spectral_efficiency
        rs = 20e6 / eta
        assert CARRIER.symbol_rate_sps == pytest.approx(rs)
        assert CARRIER.transmit_rate_bps == pytest.approx(rs * 2)
        assert CARRIER.fec_rate_effective == pytest.approx(eta / 2)
        assert CARRIER.occupied_bandwidth_hz == pytest.approx(rs * 1.2)
        assert CARRIER.minimum_allocated_bandwidth_hz == pytest.approx(rs * 1.3)
        assert CARRIER.noise_bandwidth_dbhz == pytest.approx(10 * math.log10(rs))

    def test_allocated_bandwidth_is_rounded_up_to_the_step(self):
        c = CarrierSpec(Dvbs2Catalog().get("QPSK", "3/4"), 20e6, 0.0, 0.2, 1.3, 10e3)
        assert c.allocated_bandwidth_hz >= c.minimum_allocated_bandwidth_hz
        assert c.allocated_bandwidth_hz - c.minimum_allocated_bandwidth_hz < 10e3
        assert (c.allocated_bandwidth_hz / 10e3) == pytest.approx(round(c.allocated_bandwidth_hz / 10e3))

    def test_overhead_raises_the_symbol_rate(self):
        plain = CarrierSpec(Dvbs2Catalog().get("QPSK", "3/4"), 20e6)
        more = CarrierSpec(Dvbs2Catalog().get("QPSK", "3/4"), 20e6, overhead_pct=10.0)
        assert more.symbol_rate_sps == pytest.approx(plain.symbol_rate_sps * 1.1)

    def test_spreading_gain_reduces_the_noise_bandwidth(self):
        plain = CarrierSpec(Dvbs2Catalog().get("QPSK", "3/4"), 20e6)
        spread = CarrierSpec(Dvbs2Catalog().get("QPSK", "3/4"), 20e6, spreading_gain_db=3.0)
        assert plain.noise_bandwidth_dbhz - spread.noise_bandwidth_dbhz == pytest.approx(3.0)

    @pytest.mark.parametrize("kwargs", [{"information_rate_bps": 0}, {"overhead_pct": -1}, {"roll_off": 1.5}, {"system_margin_db": -1}])
    def test_validation(self, kwargs):
        base = {"modcod": Dvbs2Catalog().get("QPSK", "3/4"), "information_rate_bps": 20e6}
        with pytest.raises(ValueError):
            CarrierSpec(**{**base, **kwargs})


class TestSpecValidation:
    def test_downlink_lnb_is_given_once_or_chosen_automatically(self):
        site = StationSite(LOCATION, Frequency.from_ghz(12), Antenna(Distance(1.8)))
        with pytest.raises(ValueError):
            DownlinkSpec(site, DENSITIES, 40.0, lnb_noise_figure_db=1.0, lnb_temperature_k=75.0)
        automatic = DownlinkSpec(site, DENSITIES, 40.0)
        assert automatic.lnb_is_automatic
        assert automatic.lnb_temperature == pytest.approx(290 * (10 ** 0.1 - 1))  # типовой шум-фактор 1.0 дБ

    def test_lnb_temperature_from_noise_figure(self):
        site = StationSite(LOCATION, Frequency.from_ghz(12), Antenna(Distance(1.8)))
        spec = DownlinkSpec(site, DENSITIES, 40.0, lnb_noise_figure_db=1.0)
        assert spec.lnb_temperature == pytest.approx(290 * (10 ** 0.1 - 1))
        assert DownlinkSpec(site, DENSITIES, 40.0, lnb_temperature_k=80.0).lnb_temperature == 80.0

    def test_availability_target(self):
        with pytest.raises(ValueError):
            AvailabilityTarget(99.5, 99.0)  # uplink не может быть хуже общей
        with pytest.raises(ValueError):
            AvailabilityTarget(80.0)

    def test_fixed_antenna_gain_overrides_the_formula(self):
        site = StationSite(LOCATION, Frequency.from_ghz(12), Antenna(Distance(1.8)), antenna_gain_dbi=47.0)
        assert site.gain_dbi == 47.0


class TestSaturationAndTransponder:
    def test_geometry_under_the_satellite(self, result):
        assert result.uplink_general.elevation_deg == pytest.approx(90.0)
        assert result.uplink_general.distance_km == pytest.approx(35786.0, abs=0.01)
        assert result.uplink_general.delay_s == pytest.approx(35786.0 / 299792.458)

    def test_uplink_eirp_for_saturation(self, result):
        d_m = 35786e3
        expected = -85.0 - 3.0 + 10 * math.log10(4 * math.pi * d_m**2) + StepPropagation.GAS_CLEAR + 0.4
        assert result.saturation.uplink_eirp_for_saturation_dbw == pytest.approx(expected)

    def test_saturation_c_over_no(self, result):
        wavelength = C / 14e9
        fspl = 20 * math.log10(4 * math.pi * 35786e3 / wavelength)
        expected = result.saturation.uplink_eirp_for_saturation_dbw - 0.4 - fspl - 0.10 + 3.0 + K
        assert result.saturation.uplink_c_over_no_dbhz == pytest.approx(expected)
        assert result.saturation.gain_1m2_db == pytest.approx(10 * math.log10(4 * math.pi / wavelength**2))

    def test_back_off_bookkeeping_in_clear_sky(self, result):
        clear = result.case("Clear")
        e_sat_up = result.saturation.uplink_eirp_for_saturation_dbw
        ibo_pc = e_sat_up - EIRP_UP
        assert clear.uplink.ibo_per_carrier_db == pytest.approx(ibo_pc)
        assert clear.uplink.ibo_total_db == 4.5
        # OBO на несущую = OBO total + (IBO_pc − IBO total); EIRP несущей = EIRP насыщения − OBO_pc
        assert clear.downlink.obo_per_carrier_db == pytest.approx(3.0 + ibo_pc - 4.5)
        assert clear.downlink.eirp_per_carrier_dbw == pytest.approx(50.0 - (3.0 + ibo_pc - 4.5))

    def test_ibo_total_comes_from_the_twta_curve_when_not_given(self):
        up_site = StationSite(LOCATION, Frequency.from_ghz(14), Antenna(Distance(3.0)))
        down_site = StationSite(LOCATION, Frequency.from_ghz(12), Antenna(Distance(1.8)))
        b = CarrierBudget(
            UplinkSpec(up_site, DENSITIES, 140.0),
            DownlinkSpec(down_site, DENSITIES, 40.0, lnb_noise_figure_db=1.0),
            51.5,
            TransponderSpec(-85.0, 0.0, 3.0, 50.0, Frequency.from_mhz(36), 2.9, 20.0),
            CARRIER,
            AvailabilityTarget(99.5),
            StepPropagation(),
        )
        r = b.evaluate(EIRP_UP, 0.2)
        assert r.transponder_backoff.source == "curve"
        assert r.transponder_backoff.ibo_db == pytest.approx(5.9755)  # кривая TWTA (несколько несущих): OBO 1 ↔ IBO 0, OBO 3 ↔ IBO 6.29


class TestUplink:
    def test_thermal_c_over_no(self, result):
        wavelength = C / 14e9
        fspl = 20 * math.log10(4 * math.pi * 35786e3 / wavelength)
        clear = result.case("Clear").uplink
        expected = EIRP_UP - 0.4 - fspl - 0.10 + 3.0 + K
        assert clear.c_over_no_dbhz == pytest.approx(expected)
        assert clear.c_over_n_db == pytest.approx(expected - CARRIER.noise_bandwidth_dbhz)

    def test_rain_on_the_uplink_adds_the_fade_to_the_back_off(self, result):
        clear, rain = result.case("Clear").uplink, result.case("Rain Up").uplink
        fade = rain.attenuation.total_db - clear.attenuation.total_db
        assert fade > 1.0
        assert rain.ibo_per_carrier_db == pytest.approx(clear.ibo_per_carrier_db + fade)
        assert rain.c_over_no_dbhz == pytest.approx(clear.c_over_no_dbhz - fade)

    def test_a_faded_carrier_is_weaker_against_adjacent_interference_but_not_against_co_channel(self, result):
        clear, rain = result.case("Clear").uplink, result.case("Rain Up").uplink
        fade = rain.ibo_per_carrier_db - clear.ibo_per_carrier_db
        assert rain.interference.adjacent_channel_db == pytest.approx(clear.interference.adjacent_channel_db - fade)
        assert rain.interference.adjacent_satellite_db == pytest.approx(clear.interference.adjacent_satellite_db - fade)
        assert rain.interference.co_channel_db == pytest.approx(clear.interference.co_channel_db)

    def test_interference_densities_are_scaled_by_noise_bandwidth_and_back_off(self, result):
        clear = result.case("Clear").uplink
        nb = CARRIER.noise_bandwidth_dbhz
        assert clear.interference.adjacent_channel_db == pytest.approx(142.0 - nb - clear.ibo_per_carrier_db)
        assert clear.interference.adjacent_satellite_db == pytest.approx(120.0 - nb - clear.ibo_per_carrier_db)
        assert clear.interference.co_channel_db == pytest.approx(125.0 - nb - clear.ibo_per_carrier_db)
        # C/IMo — к несущей при насыщении усилителя; рабочая точка ниже на его выходной бэк-офф
        assert clear.interference.intermodulation_db == pytest.approx(140.0 - nb - result.hpa_backoff.obo_db)

    def test_the_hpa_intermodulation_falls_by_10_lg_n_with_n_carriers_in_the_amplifier(self):
        # отчёты SatMaster: N = 4 носителя на HPA — C/IM вверх ниже ровно на 6.02 дБ
        one = make_budget(hpa_output_backoff_db=1.0, carriers_per_hpa=1).evaluate(EIRP_UP, 0.2).case("Clear").uplink
        four = make_budget(hpa_output_backoff_db=1.0, carriers_per_hpa=4).evaluate(EIRP_UP, 0.2).case("Clear").uplink
        nb = CARRIER.noise_bandwidth_dbhz
        assert one.interference.intermodulation_db == pytest.approx(140.0 - nb - 1.0)
        assert four.interference.intermodulation_db - one.interference.intermodulation_db == pytest.approx(-10 * math.log10(4))

    def test_combined_c_over_n_plus_i(self, result):
        up = result.case("Clear").uplink
        i = up.interference
        assert up.c_over_ni_db == pytest.approx(comb(up.c_over_n_db, i.adjacent_channel_db, i.adjacent_satellite_db, i.co_channel_db, i.intermodulation_db))
        assert up.eb_over_nio_db == pytest.approx(up.c_over_ni_db - 10 * math.log10(CARRIER.modcod.spectral_efficiency))

    def test_rain_on_the_downlink_does_not_touch_the_uplink(self, result):
        assert result.case("Rain Dn").uplink.c_over_no_dbhz == pytest.approx(result.case("Clear").uplink.c_over_no_dbhz)

    def test_power_control_compensates_the_fade_up_to_the_available_amount(self):
        plain = make_budget().evaluate(EIRP_UP, 0.2).case("Rain Up").uplink
        controlled = make_budget(power_control=1.5).evaluate(EIRP_UP, 0.2).case("Rain Up").uplink
        assert plain.power_control_used_db == 0.0
        assert controlled.power_control_used_db == pytest.approx(1.5)
        assert controlled.eirp_dbw == pytest.approx(EIRP_UP + 1.5)
        assert controlled.c_over_no_dbhz == pytest.approx(plain.c_over_no_dbhz + 1.5)

    def test_power_control_never_exceeds_the_fade(self):
        huge = make_budget(power_control=40.0).evaluate(EIRP_UP, 0.2)
        up = huge.case("Rain Up").uplink
        assert up.power_control_used_db == pytest.approx(up.attenuation.total_db - huge.case("Clear").uplink.attenuation.total_db)
        assert huge.case("Clear").uplink.power_control_used_db == 0.0


class TestDownlink:
    def test_clear_sky_system_noise_and_g_over_t(self, result):
        down = result.case("Clear").downlink
        coupling = 10 ** (0.3 / 10)
        t = (40.0 + COSMIC) / coupling + 290 * (1 - 1 / coupling) + 290 * (10 ** 0.1 - 1)
        gain = 20 * math.log10(1.8) + 20 * math.log10(12) + 10 * math.log10(0.65) + 20 * math.log10(math.pi * 1e9 / C)
        assert down.system_noise_k == pytest.approx(t)
        assert down.g_over_t_db_k == pytest.approx(gain - 0.3 - 10 * math.log10(t))
        assert down.noise_increase_db == 0.0 and down.degradation_db == 0.0

    def test_rain_raises_the_system_noise(self, result):
        clear, rain = result.case("Clear").downlink, result.case("Rain Dn").downlink
        absorption = rain.attenuation.rain_db + rain.attenuation.cloud_db  # сцинтилляция шум не создаёт
        inverse = 10 ** (-absorption / 10)
        # Земля и перелив (40 К сверх неба) дождём не ослабляются, ослабляется только небо
        clear_gas_db = clear.attenuation.gaseous_db
        sky_clear = MEAN * (1 - 10 ** (-clear_gas_db / 10)) + COSMIC * 10 ** (-clear_gas_db / 10)
        ground = max(0.0, 40.0 - sky_clear)
        # температура дождя — по приземной (калибровка SatMaster: 131.2 + 0.536·Ts)
        rain_k = calculate_rain_mean_radiating_temperature_k(290.0)
        antenna_k = (40.0 - ground + COSMIC) * inverse + rain_k * (1 - inverse) + ground
        coupling = 10 ** (0.3 / 10)
        expected_t = antenna_k / coupling + 290 * (1 - 1 / coupling) + 290 * (10 ** 0.1 - 1)
        assert rain.system_noise_k == pytest.approx(expected_t)
        assert rain.noise_increase_db == pytest.approx(10 * math.log10(expected_t / clear.system_noise_k))
        extra_fade = rain.attenuation.total_db - clear.attenuation.total_db
        assert rain.degradation_db == pytest.approx(extra_fade + rain.noise_increase_db)
        assert rain.g_over_t_db_k == pytest.approx(clear.g_over_t_db_k - rain.noise_increase_db)

    def test_downlink_c_over_no(self, result):
        down = result.case("Clear").downlink
        fspl = 20 * math.log10(4 * math.pi * 35786e3 * 12e9 / C)
        expected = down.eirp_per_carrier_dbw - 0.2 - fspl - 0.10 + down.g_over_t_db_k + K
        assert down.c_over_no_dbhz == pytest.approx(expected)

    def test_uplink_rain_lowers_the_carrier_power_leaving_the_satellite(self, result):
        clear, rain = result.case("Clear").downlink, result.case("Rain Up").downlink
        fade = result.case("Rain Up").uplink.ibo_per_carrier_db - result.case("Clear").uplink.ibo_per_carrier_db
        assert rain.eirp_per_carrier_dbw == pytest.approx(clear.eirp_per_carrier_dbw - fade)
        assert rain.obo_per_carrier_db == pytest.approx(clear.obo_per_carrier_db + fade)

    def test_transponder_intermodulation_is_a_fixed_input(self, result):
        for case in result.cases:
            assert case.downlink.interference.intermodulation_db == 20.0

    def test_downlink_rain_does_not_change_downlink_interference(self, result):
        assert result.case("Rain Dn").downlink.interference == result.case("Clear").downlink.interference


class TestEndToEnd:
    def test_totals_are_the_inverse_sums_of_the_two_legs(self, result):
        for case in result.cases:
            up, down, total = case.uplink, case.downlink, case.end_to_end
            assert total.c_over_no_dbhz == pytest.approx(comb(up.c_over_no_dbhz, down.c_over_no_dbhz))
            assert total.interference.adjacent_channel_db == pytest.approx(comb(up.interference.adjacent_channel_db, down.interference.adjacent_channel_db))
            assert total.interference.co_channel_db == pytest.approx(comb(up.interference.co_channel_db, down.interference.co_channel_db))
            assert total.c_over_i_db == pytest.approx(total.interference.total_db)
            assert total.c_over_ni_db == pytest.approx(comb(total.c_over_n_db, total.c_over_i_db))
            assert total.c_over_n0io_dbhz == pytest.approx(total.c_over_ni_db + CARRIER.noise_bandwidth_dbhz)

    def test_margin_chain(self, result):
        e = result.case("Clear").end_to_end
        assert e.implementation_loss_db == 0.5 and e.system_margin_db == 1.0
        assert e.net_es_over_nio_db == pytest.approx(e.c_over_ni_db - 1.5)
        assert e.required_es_over_nio_db == pytest.approx(4.03)
        assert e.excess_margin_db == pytest.approx(e.net_es_over_nio_db - 4.03)
        assert e.eb_over_nio_db == pytest.approx(e.c_over_ni_db - 10 * math.log10(CARRIER.modcod.spectral_efficiency))

    def test_rain_cases_have_less_margin_than_clear_sky(self, result):
        clear = result.case("Clear").end_to_end.excess_margin_db
        assert result.case("Rain Up").end_to_end.excess_margin_db < clear
        assert result.case("Rain Dn").end_to_end.excess_margin_db < clear
        assert result.worst_excess_margin_db == min(
            result.case("Rain Up").end_to_end.excess_margin_db, result.case("Rain Dn").end_to_end.excess_margin_db
        )

    def test_more_power_means_more_margin_until_interference_limits(self, budget):
        margins = [budget.evaluate(e, 0.2).case("Clear").end_to_end.excess_margin_db for e in (60, 64, 68)]
        assert margins == sorted(margins)

    def test_the_real_weak_point_can_be_seen(self, result):
        # Помеха сильнее теплового шума на этой линии: C/I total ограничивает C/(N+I)
        e = result.case("Clear").end_to_end
        assert e.c_over_ni_db < min(e.c_over_n_db, e.c_over_i_db)


class TestEirpDensityAndStationPower:
    def test_eirp_density(self, result):
        clear = result.case("Clear")
        nb = CARRIER.noise_bandwidth_dbhz
        gain_up = clear.uplink.eirp_dbw - result.station_power.flange_power_dbw
        assert clear.eirp_density.flange_transmit_dbw_hz == pytest.approx(result.station_power.flange_power_dbw - nb)
        assert clear.eirp_density.satellite_dbw_hz == pytest.approx(clear.downlink.eirp_per_carrier_dbw - nb)
        assert gain_up == pytest.approx(result.station_power.antenna_gain_dbi)

    def test_hpa_power(self, result):
        sp = result.station_power
        gain = 20 * math.log10(3.0) + 20 * math.log10(14) + 10 * math.log10(0.65) + 20 * math.log10(math.pi * 1e9 / C)
        assert sp.antenna_gain_dbi == pytest.approx(gain)
        assert sp.flange_power_dbw == pytest.approx(EIRP_UP - gain)
        # потери волновода 0.5 дБ + output back-off TWTA с одной несущей QPSK на весь транспондер (OBO 1 дБ)
        assert sp.hpa_output_backoff_db == pytest.approx(1.0)
        assert sp.hpa_power_dbw == pytest.approx(EIRP_UP - gain + 0.5 + 1.0)
        assert sp.hpa_power_w == pytest.approx(10 ** (sp.hpa_power_dbw / 10))

    def test_hpa_backoff_and_multiple_carriers_raise_the_hpa_power(self):
        base = make_budget(hpa_output_backoff_db=0.0).evaluate(EIRP_UP, 0.2).station_power
        more = make_budget(hpa_output_backoff_db=2.0, carriers_per_hpa=4).evaluate(EIRP_UP, 0.2).station_power
        assert more.hpa_power_dbw == pytest.approx(base.hpa_power_dbw + 2.0 + 10 * math.log10(4))

    def test_power_control_reserve_is_part_of_the_hpa_size(self):
        base = make_budget().evaluate(EIRP_UP, 0.2).station_power
        reserve = make_budget(power_control=2.0).evaluate(EIRP_UP, 0.2).station_power
        assert reserve.total_eirp_dbw == pytest.approx(EIRP_UP + 2.0)
        assert reserve.hpa_power_dbw == pytest.approx(base.hpa_power_dbw + 2.0)


class TestSpaceSegment:
    def test_utilization(self, result):
        s = result.space_segment
        eta = CARRIER.modcod.spectral_efficiency
        rs = 20e6 / eta
        clear = result.case("Clear")
        assert s.symbol_rate_sps == pytest.approx(rs)
        assert s.occupied_bandwidth_hz == pytest.approx(rs * 1.2)
        assert s.bandwidth_used_pct == pytest.approx(CARRIER.allocated_bandwidth_hz / 36e6 * 100)
        transponder_power = 50.0 - 3.0
        assert s.used_power_dbw == pytest.approx(clear.downlink.eirp_per_carrier_dbw)
        assert s.power_used_pct == pytest.approx(10 ** ((clear.downlink.eirp_per_carrier_dbw - transponder_power) / 10) * 100)
        assert s.power_equivalent_bandwidth_hz == pytest.approx(s.power_used_pct / 100 * 36e6)

    def test_limited_by_the_larger_share_and_max_carriers(self, result):
        s = result.space_segment
        larger = max(s.power_used_pct, s.bandwidth_used_pct)
        assert s.limited_by == ("Power" if s.power_used_pct >= s.bandwidth_used_pct else "Bandwidth")
        assert s.max_carriers == pytest.approx(100.0 / larger)

    def test_link_efficiency_uses_the_larger_of_bandwidth_and_power_equivalent_bandwidth(self, result):
        s = result.space_segment
        effective = max(s.allocated_bandwidth_hz, s.power_equivalent_bandwidth_hz)
        assert s.link_efficiency_bps_hz == pytest.approx(20e6 / effective)

    def test_more_uplink_power_uses_more_of_the_transponder(self, budget):
        low = budget.evaluate(60.0, 0.2).space_segment.power_used_pct
        high = budget.evaluate(68.0, 0.2).space_segment.power_used_pct
        assert high > low


class TestAvailability:
    def test_split_and_downtime(self, result):
        assert result.uplink_unavailability_pct == pytest.approx(0.2)
        assert (1 - result.uplink_unavailability_pct / 100) * (1 - result.downlink_unavailability_pct / 100) == pytest.approx(0.995)
        up = result.uplink_general
        assert up.availability_pct == pytest.approx(99.8)
        assert up.downtime_hours == pytest.approx(0.002 * 8766)
        assert up.worst_month_availability_pct == pytest.approx(100 - 2.85 * 0.2**0.87)
        assert up.worst_month_downtime_hours == pytest.approx(2.85 * 0.2**0.87 / 100 * 730.5)

    def test_given_uplink_availability_is_used_by_default(self):
        r = make_budget(availability=AvailabilityTarget(99.5, 99.9)).evaluate(EIRP_UP)
        assert r.uplink_unavailability_pct == pytest.approx(0.1)

    def test_default_split_is_even(self):
        r = make_budget(availability=AvailabilityTarget(99.0)).evaluate(EIRP_UP)
        assert r.uplink_unavailability_pct == pytest.approx(0.5)

    def test_longer_outage_budget_means_more_rain_fade(self, budget):
        short = budget.evaluate(EIRP_UP, 0.05).case("Rain Up").uplink.attenuation.rain_db
        long_ = budget.evaluate(EIRP_UP, 0.4).case("Rain Up").uplink.attenuation.rain_db
        assert short > long_


class TestSizing:
    def test_sized_link_just_meets_the_requirement_in_both_rain_cases(self):
        r = make_budget(availability=AvailabilityTarget(99.5)).sized()
        assert r.case("Rain Up").end_to_end.excess_margin_db == pytest.approx(0.0, abs=0.01)
        assert r.case("Rain Dn").end_to_end.excess_margin_db == pytest.approx(0.0, abs=0.01)
        assert r.case("Clear").end_to_end.excess_margin_db > 0

    def test_sized_eirp_is_minimal(self):
        b = make_budget(availability=AvailabilityTarget(99.5))
        eirp, p_up = b.size_uplink_eirp()
        assert b.evaluate(eirp, p_up).worst_excess_margin_db >= -1e-6
        assert b.evaluate(eirp - 0.05, p_up).worst_excess_margin_db < 0

    def test_the_split_minimises_the_required_power(self):
        b = make_budget(availability=AvailabilityTarget(99.5))
        eirp, p_up = b.size_uplink_eirp()
        total = 0.5
        for other in (total * 0.1, total * 0.3, total * 0.7, total * 0.9):
            assert b._required_eirp_for_split(other) >= eirp - 1e-3

    def test_split_follows_the_stronger_leg(self):
        # Сильный дождь на downlink → ему достаётся большая часть допустимого простоя
        heavy_down = make_budget(StepPropagation(1.0, 6.0), AvailabilityTarget(99.5)).sized()
        heavy_up = make_budget(StepPropagation(6.0, 1.0), AvailabilityTarget(99.5)).sized()
        assert heavy_down.downlink_unavailability_pct > heavy_up.downlink_unavailability_pct

    def test_a_given_uplink_availability_is_respected(self):
        r = make_budget(availability=AvailabilityTarget(99.5, 99.9)).sized()
        assert r.uplink_unavailability_pct == pytest.approx(0.1)
        assert r.worst_excess_margin_db >= -0.01

    def test_stricter_availability_needs_more_power(self):
        easy = make_budget(availability=AvailabilityTarget(99.0)).size_uplink_eirp()[0]
        hard = make_budget(availability=AvailabilityTarget(99.9)).size_uplink_eirp()[0]
        assert hard > easy

    def test_unreachable_requirement_gives_the_best_effort_result_marked_so(self):
        # C/IM транспондера 0 дБ ограничивает C/I сверху: нужный Es/No недостижим при любой мощности
        up_site = StationSite(LOCATION, Frequency.from_ghz(14), Antenna(Distance(3.0)))
        down_site = StationSite(LOCATION, Frequency.from_ghz(12), Antenna(Distance(1.8)))
        b = CarrierBudget(
            UplinkSpec(up_site, DENSITIES, 140.0),
            DownlinkSpec(down_site, DENSITIES, 40.0, lnb_noise_figure_db=1.0),
            51.5,
            TransponderSpec(-85.0, 0.0, 3.0, 50.0, Frequency.from_mhz(36), 3.0, 0.0, 4.5),
            CARRIER,
            AvailabilityTarget(99.5),
            StepPropagation(),
        )
        result = b.sized()
        assert result.sizing_unreachable and result.worst_excess_margin_db < 0
        # мощность — там, где запас перестаёт расти или где несущая занимает всю мощность транспондера, а не потолок поиска
        eirp, p_up = b.size_uplink_eirp()
        assert eirp < 120.0 and result.space_segment.power_used_pct <= 100.0 + 1e-6
        # дальше рабочей точки подбор не идёт (как SatMaster): там несущая уводила бы транспондер к насыщению
        cap = b.power_cap_eirp()
        assert cap is not None and b.evaluate(cap, p_up).worst_excess_margin_db - result.worst_excess_margin_db < 0.5

    def test_a_reachable_requirement_is_not_marked(self):
        assert not make_budget().sized().sizing_unreachable


class TestGeometryChecks:
    def test_a_station_below_the_horizon_is_rejected(self):
        up_site = StationSite(GroundLocation(0.0, -150.0), Frequency.from_ghz(14), Antenna(Distance(3.0)))
        down_site = StationSite(LOCATION, Frequency.from_ghz(12), Antenna(Distance(1.8)))
        with pytest.raises(ValueError, match="below the horizon"):
            CarrierBudget(
                UplinkSpec(up_site, DENSITIES, 140.0),
                DownlinkSpec(down_site, DENSITIES, 40.0, lnb_noise_figure_db=1.0),
                51.5,
                TransponderSpec(-85.0, 0.0, 3.0, 50.0, Frequency.from_mhz(36), 3.0, 20.0, 4.5),
                CARRIER,
                AvailabilityTarget(99.5),
                StepPropagation(),
            )

    def test_two_different_sites_have_different_geometry(self):
        up_site = StationSite(GroundLocation(40.0, 51.5), Frequency.from_ghz(14), Antenna(Distance(3.0)))
        down_site = StationSite(GroundLocation(0.0, 51.5), Frequency.from_ghz(12), Antenna(Distance(1.8)))
        b = CarrierBudget(
            UplinkSpec(up_site, DENSITIES, 140.0),
            DownlinkSpec(down_site, DENSITIES, 40.0, lnb_noise_figure_db=1.0),
            51.5,
            TransponderSpec(-85.0, 0.0, 3.0, 50.0, Frequency.from_mhz(36), 3.0, 20.0, 4.5),
            CARRIER,
            AvailabilityTarget(99.5),
            StepPropagation(),
        )
        r = b.evaluate(EIRP_UP, 0.2)
        assert r.uplink_general.elevation_deg < r.downlink_general.elevation_deg
        assert r.uplink_general.distance_km > r.downlink_general.distance_km


class TestHpaPowerAndSplit:
    def test_hpa_power_roundtrip(self):
        b = make_budget(hpa_output_backoff_db=1.5, carriers_per_hpa=2, power_control=1.0)
        for eirp in (60.0, 66.0, 72.5):
            hpa_w = b.evaluate(eirp, 0.2).station_power.hpa_power_w
            assert b.eirp_for_hpa_power_w(hpa_w) == pytest.approx(eirp, abs=1e-9)

    def test_hpa_power_must_be_positive(self):
        with pytest.raises(ValueError):
            make_budget().eirp_for_hpa_power_w(0.0)

    def test_balanced_split_equalises_the_two_rain_margins(self):
        b = make_budget(availability=AvailabilityTarget(99.5))
        p_up = b.balanced_split(EIRP_UP)
        r = b.evaluate(EIRP_UP, p_up)
        assert r.case("Rain Up").end_to_end.excess_margin_db == pytest.approx(
            r.case("Rain Dn").end_to_end.excess_margin_db, abs=1e-4
        )

    def test_balanced_split_gives_the_best_worst_case(self):
        b = make_budget(availability=AvailabilityTarget(99.5))
        p_up = b.balanced_split(EIRP_UP)
        best = b.evaluate(EIRP_UP, p_up).worst_excess_margin_db
        for other in (p_up * 0.5, p_up * 1.5):
            assert b.evaluate(EIRP_UP, other).worst_excess_margin_db <= best + 1e-6

    def test_a_given_uplink_availability_wins(self):
        b = make_budget(availability=AvailabilityTarget(99.5, 99.9))
        assert b.balanced_split(EIRP_UP) == pytest.approx(0.1)


def automatic_budget(modulation="QPSK", fec="3/4", **transponder_kw):
    """Everything about back-off left to the program: transponder IBO/OBO, C/IM and the HPA back-off."""
    carrier = CarrierSpec(Dvbs2Catalog().get(modulation, fec), 20e6, 0.0, 0.20, 1.3, 10e3, 0.0, 1.0)
    up_site = StationSite(LOCATION, Frequency.from_ghz(14), Antenna(Distance(3.0), 0.65), 45.0, None, 0.5, 0.4, 0.0)
    down_site = StationSite(LOCATION, Frequency.from_ghz(12), Antenna(Distance(1.8), 0.65), 45.0, None, 0.3, 0.2, 0.0)
    return CarrierBudget(
        UplinkSpec(up_site, DENSITIES, 140.0),
        DownlinkSpec(down_site, DENSITIES, 40.0, lnb_noise_figure_db=1.0),
        51.5,
        TransponderSpec(-85.0, 0.0, 3.0, 50.0, Frequency.from_mhz(36), **transponder_kw),
        carrier,
        AvailabilityTarget(99.5, 99.8),
        StepPropagation(),
    )


class TestAutomaticBackoff:
    def test_nothing_given_follows_the_modcod(self):
        r = automatic_budget("QPSK", "3/4").evaluate(EIRP_UP, 0.2)
        assert r.transponder_backoff.source == "modcod" and r.hpa_backoff.source == "modcod"
        assert (r.transponder_backoff.ibo_db, r.transponder_backoff.obo_db) == (pytest.approx(2.5), 1.0)  # EBU 2007, OBO ≥ 1 дБ
        assert r.hpa_backoff.obo_db == 1.0

    def test_the_back_off_grows_with_the_modulation_order(self):
        qpsk = automatic_budget("QPSK", "3/4").evaluate(EIRP_UP, 0.2)
        apsk = automatic_budget("16APSK", "3/4").evaluate(EIRP_UP, 0.2)
        assert apsk.transponder_backoff.obo_db > qpsk.transponder_backoff.obo_db
        assert apsk.station_power.hpa_output_backoff_db > qpsk.station_power.hpa_output_backoff_db
        # больший back-off HPA → больше требуемая мощность HPA при той же EIRP
        assert apsk.station_power.hpa_power_dbw - qpsk.station_power.hpa_power_dbw == pytest.approx(1.6 - 1.0)

    def test_the_transponder_total_output_power_follows_the_automatic_back_off(self):
        r = automatic_budget("16APSK", "3/4").evaluate(EIRP_UP, 0.2)
        clear = r.case("Clear").downlink
        transponder_power = 50.0 - 1.6
        assert r.space_segment.power_used_pct == pytest.approx(
            10 ** ((clear.eirp_per_carrier_dbw - transponder_power) / 10) * 100
        )

    def test_without_c_over_im_there_is_no_intermodulation(self):
        r = automatic_budget("QPSK", "3/4").evaluate(EIRP_UP, 0.2)
        down = r.case("Clear").downlink
        assert down.interference.intermodulation_db == math.inf
        assert r.case("Clear").end_to_end.interference.intermodulation_db == pytest.approx(
            r.case("Clear").uplink.interference.intermodulation_db, abs=1e-9
        )

    def test_intermodulation_lowers_the_total_when_it_is_given(self):
        none = automatic_budget("QPSK", "3/4").evaluate(EIRP_UP, 0.2).case("Clear").end_to_end.c_over_i_db
        some = automatic_budget("QPSK", "3/4", c_over_im_db=12.0).evaluate(EIRP_UP, 0.2).case("Clear").end_to_end.c_over_i_db
        assert some < none

    def test_a_given_obo_overrides_the_modcod_recommendation(self):
        r = automatic_budget("16APSK", "3/4", obo_total_db=2.9).evaluate(EIRP_UP, 0.2)
        assert r.transponder_backoff.source == "curve"
        assert r.transponder_backoff.ibo_db == pytest.approx(5.9755)

    def test_sizing_works_with_everything_automatic(self):
        r = automatic_budget("QPSK", "3/4").sized()
        assert r.worst_excess_margin_db == pytest.approx(0.0, abs=0.01)

    def test_a_modcod_without_a_recommendation_needs_explicit_values(self):
        from app.domain.waveform import ModCod

        carrier = CarrierSpec(ModCod("8-QAM", "3/4", 2.0, 9.0), 20e6)
        up_site = StationSite(LOCATION, Frequency.from_ghz(14), Antenna(Distance(3.0)))
        down_site = StationSite(LOCATION, Frequency.from_ghz(12), Antenna(Distance(1.8)))
        with pytest.raises(ValueError, match="No recommended back-off"):
            CarrierBudget(
                UplinkSpec(up_site, DENSITIES, 140.0),
                DownlinkSpec(down_site, DENSITIES, 40.0, lnb_noise_figure_db=1.0),
                51.5,
                TransponderSpec(-85.0, 0.0, 3.0, 50.0, Frequency.from_mhz(36)),
                carrier,
                AvailabilityTarget(99.5),
                StepPropagation(),
            )


class TestRainXpd:
    def test_xpd_is_reported_for_each_leg_from_its_own_rain(self, result):
        # у подставной модели XPD = 45 − 3·(дождь дБ)
        up_rain = result.case("Rain Up").uplink.attenuation.rain_db
        down_rain = result.case("Rain Dn").downlink.attenuation.rain_db
        assert result.uplink_general.xpd_rain_db == pytest.approx(45.0 - 3.0 * up_rain)
        assert result.downlink_general.xpd_rain_db == pytest.approx(45.0 - 3.0 * down_rain)

    def test_heavier_rain_means_worse_xpd(self, budget):
        light = budget.evaluate(EIRP_UP, 0.4).uplink_general.xpd_rain_db
        heavy = budget.evaluate(EIRP_UP, 0.05).uplink_general.xpd_rain_db
        assert heavy < light


class TestCarrierFromOtherRates:
    modcod = Dvbs2Catalog().get("QPSK", "3/4")

    def test_symbol_rate_and_information_rate_describe_the_same_carrier(self):
        by_info = CarrierSpec(self.modcod, 20e6)
        by_symbols = CarrierSpec.from_symbol_rate(self.modcod, by_info.symbol_rate_sps)
        assert by_symbols.information_rate_bps == pytest.approx(20e6)
        assert by_symbols.symbol_rate_sps == pytest.approx(by_info.symbol_rate_sps)

    def test_overhead_is_taken_into_account(self):
        by_info = CarrierSpec(self.modcod, 20e6, overhead_pct=10.0)
        by_symbols = CarrierSpec.from_symbol_rate(self.modcod, by_info.symbol_rate_sps, overhead_pct=10.0)
        assert by_symbols.information_rate_bps == pytest.approx(20e6)

    def test_occupied_bandwidth(self):
        by_bandwidth = CarrierSpec.from_occupied_bandwidth(self.modcod, 18e6, roll_off=0.25)
        assert by_bandwidth.symbol_rate_sps == pytest.approx(14.4e6)
        assert by_bandwidth.occupied_bandwidth_hz == pytest.approx(18e6)
        assert by_bandwidth.roll_off == 0.25

    def test_symbol_rate_times_efficiency_is_the_information_rate(self):
        carrier = CarrierSpec.from_symbol_rate(self.modcod, 10e6)
        assert carrier.information_rate_bps == pytest.approx(10e6 * self.modcod.spectral_efficiency)

    def test_other_options_are_passed_through(self):
        carrier = CarrierSpec.from_symbol_rate(self.modcod, 10e6, system_margin_db=1.5, spacing_factor=1.4)
        assert carrier.system_margin_db == 1.5 and carrier.spacing_factor == 1.4

    @pytest.mark.parametrize("bad", [0.0, -1.0])
    def test_invalid(self, bad):
        with pytest.raises(ValueError):
            CarrierSpec.from_symbol_rate(self.modcod, bad)
        with pytest.raises(ValueError):
            CarrierSpec.from_occupied_bandwidth(self.modcod, bad)
