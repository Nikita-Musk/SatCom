import pytest

from app.calculations.noise import (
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
