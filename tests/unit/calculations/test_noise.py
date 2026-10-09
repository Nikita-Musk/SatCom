import pytest

from app.calculations.noise import (
    calculate_antenna_noise_under_attenuation,
    calculate_receiver_noise_temperature,
    calculate_system_noise_temperature,
)


class TestReceiverNoiseTemperature:
    def test_3db_noise_figure(self):
        # 290 * (10^0.3 - 1) = 288.6 K
        assert calculate_receiver_noise_temperature(3.0) == pytest.approx(288.63, abs=0.01)

    def test_ideal_receiver(self):
        assert calculate_receiver_noise_temperature(0.0) == pytest.approx(0.0)

    def test_increases_with_noise_figure(self):
        assert calculate_receiver_noise_temperature(1.0) < calculate_receiver_noise_temperature(2.0)

    @pytest.mark.parametrize("nf", [-0.1, float("nan"), float("inf")])
    def test_invalid(self, nf):
        with pytest.raises(ValueError):
            calculate_receiver_noise_temperature(nf)


class TestSystemNoiseTemperature:
    def test_lossless_line_is_sum(self):
        assert calculate_system_noise_temperature(35.0, 100.0, 0.0) == pytest.approx(135.0)

    def test_with_line_loss(self):
        # L = 10^0.05; T = 35/L + (L-1)*290 + 288.6
        assert calculate_system_noise_temperature(35.0, 288.6, 0.5) == pytest.approx(355.2, abs=0.1)

    def test_line_loss_increases_noise(self):
        base = calculate_system_noise_temperature(35.0, 100.0, 0.0)
        assert calculate_system_noise_temperature(35.0, 100.0, 1.0) > base

    def test_invalid_line_loss(self):
        with pytest.raises(ValueError):
            calculate_system_noise_temperature(35.0, 100.0, -0.1)

    def test_invalid_temperatures(self):
        with pytest.raises(ValueError):
            calculate_system_noise_temperature(0.0, 100.0, 0.0)
        with pytest.raises(ValueError):
            calculate_system_noise_temperature(35.0, 0.0, 0.0)


class TestAntennaNoiseUnderAttenuation:
    def test_no_attenuation_keeps_clear_sky_temperature(self):
        assert calculate_antenna_noise_under_attenuation(35.0, 0.0) == pytest.approx(35.0)

    def test_3db_attenuation(self):
        # L = 1.995; T = 35/1.995 + 275*(1 - 1/1.995) = 17.54 + 137.2 = 154.7 K
        assert calculate_antenna_noise_under_attenuation(35.0, 3.0) == pytest.approx(154.7, abs=0.1)

    def test_heavy_rain_approaches_mean_radiating_temperature(self):
        assert calculate_antenna_noise_under_attenuation(35.0, 40.0) == pytest.approx(275.0, abs=0.1)

    def test_monotonic_in_attenuation(self):
        values = [calculate_antenna_noise_under_attenuation(35.0, a) for a in (0, 1, 2, 5, 10)]
        assert values == sorted(values)

    def test_custom_mean_radiating_temperature(self):
        assert calculate_antenna_noise_under_attenuation(35.0, 30.0, 260.0) == pytest.approx(260.0, abs=0.5)

    def test_invalid(self):
        with pytest.raises(ValueError):
            calculate_antenna_noise_under_attenuation(35.0, -1.0)
        with pytest.raises(ValueError):
            calculate_antenna_noise_under_attenuation(0.0, 1.0)
