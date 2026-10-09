import math

import pytest

from app.calculations.transponder import (
    carrier_power_share,
    effective_sfd_dbw_m2,
    gain_1m2_db,
    interference_c_over_i_db,
    link_downtime_hours,
    noise_bandwidth_dbhz,
    split_unavailability,
    spreading_loss_db,
    thermal_c_over_no_dbhz,
    worst_month_unavailability_pct,
    uplink_eirp_for_saturation_dbw,
)


class TestSpreadingAndGain:
    def test_spreading_loss_equals_fspl_minus_gain_of_one_square_metre(self):
        f, d = 12.0, 38000.0
        fspl = 92.45 + 20 * math.log10(f) + 20 * math.log10(d)
        assert spreading_loss_db(d) == pytest.approx(fspl - gain_1m2_db(f), abs=0.01)

    def test_spreading_loss_at_geo_distance(self):
        # 10·log10(4π) + 20·log10(35786e3) = 10.99 + 151.07
        assert spreading_loss_db(35786.0) == pytest.approx(162.06, abs=0.01)

    def test_gain_1m2_at_ku_band(self):
        # λ = 0.02498 m at 12 GHz → 10·log10(4π/λ²) = 43.04 dB
        assert gain_1m2_db(12.0) == pytest.approx(43.04, abs=0.01)

    def test_gain_1m2_grows_6db_per_octave(self):
        assert gain_1m2_db(24.0) - gain_1m2_db(12.0) == pytest.approx(6.02, abs=0.01)

    @pytest.mark.parametrize("bad", [0.0, -1.0, float("inf")])
    def test_invalid_distance(self, bad):
        with pytest.raises(ValueError):
            spreading_loss_db(bad)


class TestEffectiveSfd:
    def test_reference_receive_sensitivity(self):
        assert effective_sfd_dbw_m2(-85.0, 2.0, 2.0) == -85.0

    def test_better_g_over_t_needs_less_flux(self):
        assert effective_sfd_dbw_m2(-85.0, 5.0, 2.0) == pytest.approx(-88.0)

    def test_pad_raises_the_required_flux(self):
        assert effective_sfd_dbw_m2(-85.0, 2.0, 2.0, 3.0) == pytest.approx(-82.0)

    def test_saturation_eirp(self):
        # SFD −87 + spreading loss 162.06 + 1.1 dB losses
        assert uplink_eirp_for_saturation_dbw(-87.0, 35786.0, 1.1) == pytest.approx(76.16, abs=0.01)


class TestLinkEquation:
    def test_thermal_c_over_no(self):
        # 60 − 200 + 5 + 228.6 = 93.6
        assert thermal_c_over_no_dbhz(60.0, 200.0, 5.0) == pytest.approx(93.6)

    def test_noise_bandwidth(self):
        assert noise_bandwidth_dbhz(10e6) == pytest.approx(70.0)


class TestCarrierShare:
    def test_equal_share_at_total_backoff(self):
        assert carrier_power_share(4.0, 4.0) == pytest.approx(1.0)

    def test_quarter_of_the_power_for_6db_more_backoff(self):
        assert carrier_power_share(10.02, 4.0) == pytest.approx(0.25, abs=0.001)

    def test_driving_harder_takes_more(self):
        assert carrier_power_share(2.0, 4.0) > 1.0


class TestInterferenceDensity:
    def test_scaling(self):
        # Csat/Io 142 dBHz, NB 70 dBHz, back-off 10 dB → 62 dB
        assert interference_c_over_i_db(142.0, 70.0, 10.0) == pytest.approx(62.0)

    def test_more_backoff_means_better_c_over_i(self):
        assert interference_c_over_i_db(142.0, 70.0, 12.0) < interference_c_over_i_db(142.0, 70.0, 8.0)


class TestAvailability:
    def test_downtime_hours(self):
        assert link_downtime_hours(99.5) == pytest.approx(43.83)
        assert link_downtime_hours(100.0) == 0.0
        assert link_downtime_hours(99.9, 730.0) == pytest.approx(0.73)

    def test_downtime_range(self):
        with pytest.raises(ValueError):
            link_downtime_hours(101.0)

    def test_split_keeps_the_overall_availability(self):
        down = split_unavailability(99.5, 0.4)
        assert (1 - 0.4 / 100) * (1 - down / 100) == pytest.approx(0.995)
        assert down == pytest.approx(0.1004, abs=0.0001)

    def test_all_unavailability_in_one_leg(self):
        assert split_unavailability(99.5, 0.0) == pytest.approx(0.5)

    @pytest.mark.parametrize("up", [0.5, 0.6, -0.1])
    def test_uplink_share_out_of_range(self, up):
        with pytest.raises(ValueError):
            split_unavailability(99.5, up)

    def test_invalid_overall(self):
        with pytest.raises(ValueError):
            split_unavailability(100.0, 0.0)


class TestWorstMonth:
    def test_p841_global_values(self):
        # p = 0.4321 %  →  2.85·0.4321^0.87 = 1.3735 %;   p = 0.0683 %  →  0.2758 %
        assert worst_month_unavailability_pct(0.4321) == pytest.approx(1.3735, abs=0.0005)
        assert worst_month_unavailability_pct(0.0683) == pytest.approx(0.2758, abs=0.0005)

    def test_worst_month_is_always_worse_than_the_average_year(self):
        for p in (0.001, 0.01, 0.1, 1.0, 5.0):
            assert worst_month_unavailability_pct(p) > p

    def test_monotonic(self):
        values = [worst_month_unavailability_pct(p) for p in (0.01, 0.05, 0.2, 1.0)]
        assert values == sorted(values)

    def test_capped_at_100_percent(self):
        assert worst_month_unavailability_pct(90.0) == 100.0

    def test_custom_parameters(self):
        assert worst_month_unavailability_pct(1.0, q1=3.0, beta=0.0) == pytest.approx(3.0)

    def test_invalid(self):
        with pytest.raises(ValueError):
            worst_month_unavailability_pct(0.0)
