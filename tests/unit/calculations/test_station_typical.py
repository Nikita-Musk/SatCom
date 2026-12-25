import math

import pytest

from app.calculations.constants import LIGHT_SPEED
from app.calculations.station_losses import beamwidth_3db_deg, mispointing_loss_db
from app.calculations.station_typical import (
    TRACKED_MISPOINT_LOSS_DB,
    antenna_gain_dbi,
    direction_of,
    methodology_mispointing_loss_db,
    typical_antenna_efficiency,
    typical_co_channel_dbhz,
    typical_coupling_loss_db,
    measured_hpa_output_backoff_db,
    typical_hpa_output_backoff_db,
    typical_lnb_noise_figure_db,
)


class TestCouplingLoss:
    def test_vsat_and_hub(self):
        assert typical_coupling_loss_db("VSAT") == 0.3
        assert typical_coupling_loss_db("HUB") == 1.0
        assert typical_coupling_loss_db("DEFAULT") == 0.5

    def test_unknown_type(self):
        with pytest.raises(ValueError, match="Unknown station type"):
            typical_coupling_loss_db("GATEWAY")

    def test_direction_of_the_leg(self):
        assert direction_of("uplink") == "transmit" and direction_of("downlink") == "receive"


class TestAntennaGainTable:
    @pytest.mark.parametrize(
        ("diameter", "ghz", "direction", "gain"),
        [(1.2, 6.0, "transmit", 35.68), (3.7, 3.8, "receive", 41.81), (1.8, 14.25, "transmit", 46.36), (11.3, 12.5, "receive", 61.53)],
    )
    def test_the_tabulated_points_are_reproduced(self, diameter, ghz, direction, gain):
        assert antenna_gain_dbi(diameter, ghz, direction) == pytest.approx(gain, abs=1e-9)

    def test_the_gain_follows_20_log_of_the_frequency(self):
        assert antenna_gain_dbi(3.7, 6.4, "transmit") == pytest.approx(45.46 + 20 * math.log10(6.4 / 6.0))

    def test_between_the_sizes_it_follows_20_log_of_the_diameter(self):
        low, high = antenna_gain_dbi(1.8, 14.25, "transmit"), antenna_gain_dbi(2.4, 14.25, "transmit")
        assert low < antenna_gain_dbi(2.0, 14.25, "transmit") < high

    def test_outside_c_and_ku_there_is_no_table(self):
        assert antenna_gain_dbi(2.4, 20.0, "transmit") is None
        assert antenna_gain_dbi(0.6, 6.0, "transmit") is not None  # C-band: ближайший размер таблицы (1.2 м)

    def test_the_table_is_a_constant_efficiency_per_band_and_direction(self):
        # проверка самой таблицы: КПД, который она подразумевает, не зависит от диаметра
        for ghz, direction, expected in ((6.0, "transmit", 0.65), (3.8, "receive", 0.70), (14.25, "transmit", 0.60), (12.5, "receive", 0.65)):
            for diameter in (1.2, 1.8, 3.7, 7.3, 11.3):
                assert typical_antenna_efficiency(diameter, ghz, direction) == pytest.approx(expected, abs=0.005)

    def test_small_ku_dishes_are_a_little_worse(self):
        assert typical_antenna_efficiency(0.6, 14.25, "transmit") == pytest.approx(0.556, abs=0.002)
        assert typical_antenna_efficiency(0.6, 12.5, "receive") == pytest.approx(0.574, abs=0.002)

    def test_the_gain_of_the_efficiency_is_the_gain_of_the_table(self):
        efficiency = typical_antenna_efficiency(3.7, 6.0, "transmit")
        gain = 20 * math.log10(math.pi * 3.7 * 6.0e9 / LIGHT_SPEED) + 10 * math.log10(efficiency)
        assert gain == pytest.approx(45.46, abs=1e-6)

    def test_other_bands_keep_065(self):
        assert typical_antenna_efficiency(2.4, 20.0, "receive") == 0.65


class TestMispointingTable:
    @pytest.mark.parametrize(
        ("diameter", "ghz", "direction", "loss"),
        [
            (1.8, 6.2, "transmit", 0.10), (1.8, 3.8, "receive", 0.04), (1.8, 13.5, "transmit", 0.47), (1.8, 11.2, "receive", 0.32),
            (2.4, 13.5, "transmit", 0.61), (3.7, 13.5, "transmit", 0.97), (3.7, 11.2, "receive", 0.67),
            (4.5, 6.2, "transmit", 0.26), (4.5, 11.2, "receive", 0.85), (0.9, 13.5, "transmit", 0.29), (1.2, 11.2, "receive", 0.24),
        ],
    )
    def test_the_tabulated_values(self, diameter, ghz, direction, loss):
        assert methodology_mispointing_loss_db(diameter, ghz, direction) == pytest.approx(loss)

    @pytest.mark.parametrize("diameter", [6.0, 7.3, 9.3, 11.0, 13.0])
    def test_large_antennas_have_a_tracking_system(self, diameter):
        for ghz, direction in ((6.2, "transmit"), (3.8, "receive"), (13.5, "transmit"), (11.2, "receive")):
            assert methodology_mispointing_loss_db(diameter, ghz, direction) == TRACKED_MISPOINT_LOSS_DB

    def test_it_scales_as_the_square_of_the_frequency(self):
        at_table = methodology_mispointing_loss_db(2.4, 13.5, "transmit")
        assert methodology_mispointing_loss_db(2.4, 14.25, "transmit") == pytest.approx(at_table * (14.25 / 13.5) ** 2)

    def test_it_grows_with_the_diameter_until_tracking(self):
        values = [methodology_mispointing_loss_db(d, 13.5, "transmit") for d in (0.9, 1.2, 1.8, 2.4, 3.7, 4.5, 5.5)]
        assert values == sorted(values)

    def test_uplink_loses_more_than_downlink_of_the_same_band(self):
        assert methodology_mispointing_loss_db(2.4, 13.5, "transmit") > methodology_mispointing_loss_db(2.4, 11.2, "receive")

    def test_between_the_sizes_it_is_interpolated(self):
        low, high = (methodology_mispointing_loss_db(d, 13.5, "transmit") for d in (1.8, 2.4))
        assert low < methodology_mispointing_loss_db(2.1, 13.5, "transmit") < high

    def test_c_band_below_a_metre_uses_the_nearest_row(self):
        assert methodology_mispointing_loss_db(0.6, 6.2, "transmit") == methodology_mispointing_loss_db(0.9, 6.2, "transmit")

    def test_no_table_outside_c_and_ku(self):
        assert methodology_mispointing_loss_db(2.4, 20.0, "transmit") is None

    def test_the_table_is_a_fixed_angular_error_that_shrinks_with_the_size(self):
        # Из таблицы следует погрешность наведения ≈ 0.23°/√D (одна и та же в C и Ku-диапазоне):
        # потеря 12·(θe/θ3дБ)² даёт θe = θ3дБ·√(L/12)
        for ghz, direction, f_ref in ((13.5, "transmit", 13.5), (6.2, "transmit", 6.2), (11.2, "receive", 11.2)):
            for diameter in (1.8, 2.4, 3.7, 4.5):
                loss = methodology_mispointing_loss_db(diameter, f_ref, direction)
                theta_e = beamwidth_3db_deg(diameter, f_ref) * math.sqrt(loss / 12)
                assert theta_e * math.sqrt(diameter) == pytest.approx(0.229, abs=0.025), (diameter, ghz)
                assert mispointing_loss_db(diameter, f_ref, theta_e) == pytest.approx(loss)


class TestInterferenceAndLnb:
    def test_co_channel_by_band(self):
        assert typical_co_channel_dbhz(14.2) == 106.0
        assert typical_co_channel_dbhz(6.1) == 96.0
        assert typical_co_channel_dbhz(20.0) is None

    def test_lnb_noise_figure(self):
        assert typical_lnb_noise_figure_db(3.9) == 0.5
        assert typical_lnb_noise_figure_db(11.5) == 1.0
        assert typical_lnb_noise_figure_db(7.5) == 1.0


class TestHpaOutputBackoff:
    def test_one_carrier_has_none_several_have_one_decibel(self):
        assert typical_hpa_output_backoff_db(1, "QPSK", "3/4") == 0.0
        assert typical_hpa_output_backoff_db(1, "8PSK", "3/4") == 0.0
        assert typical_hpa_output_backoff_db(3, "QPSK", "3/4") == 1.0

    def test_the_typical_value_is_the_same_for_every_modcod_as_in_satmaster(self):
        assert typical_hpa_output_backoff_db(1, "16APSK", "3/4") == 0.0
        assert typical_hpa_output_backoff_db(1, "32APSK", "3/4") == 0.0
        assert typical_hpa_output_backoff_db(2, "16APSK", "3/4") == 1.0

    def test_what_16apsk_and_higher_need_on_a_twta_is_only_reported(self):
        assert measured_hpa_output_backoff_db("QPSK", "3/4") == 0.0
        assert measured_hpa_output_backoff_db("8PSK", "3/4") == 0.0
        assert measured_hpa_output_backoff_db("16APSK", "3/4") == pytest.approx(1.6)
        assert measured_hpa_output_backoff_db("32APSK", "3/4") == pytest.approx(3.2)
        assert measured_hpa_output_backoff_db("256APSK", "3/4") > 3.2
