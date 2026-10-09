import pytest
from app.calculations.pointing import (
    calculate_beamwidth_3db,
    calculate_pointing_loss,
    calculate_pointing_result,
    calculate_max_pointing_error,
    PointingResult,
)


class TestCalculateBeamwidth3db:
    def test_known_result(self):
        # λ = 0.025м (12ГГц), D=1.2м → θ = 70*0.025/1.2 = 1.458°
        result = calculate_beamwidth_3db(1.2, 12.0)
        assert result == pytest.approx(1.458, abs=0.01)

    def test_larger_antenna_has_narrower_beam(self):
        beam_small = calculate_beamwidth_3db(1.2, 12.0)
        beam_large = calculate_beamwidth_3db(2.4, 12.0)
        assert beam_large < beam_small

    def test_double_diameter_halves_beamwidth(self):
        beam_1 = calculate_beamwidth_3db(1.2, 12.0)
        beam_2 = calculate_beamwidth_3db(2.4, 12.0)
        assert beam_2 == pytest.approx(beam_1 / 2, abs=0.01)

    def test_higher_frequency_narrower_beam(self):
        beam_low = calculate_beamwidth_3db(1.2, 6.0)
        beam_high = calculate_beamwidth_3db(1.2, 12.0)
        assert beam_high < beam_low

    def test_double_frequency_halves_beamwidth(self):
        beam_1 = calculate_beamwidth_3db(1.2, 6.0)
        beam_2 = calculate_beamwidth_3db(1.2, 12.0)
        assert beam_2 == pytest.approx(beam_1 / 2, abs=0.01)

    def test_rejects_zero_diameter(self):
        with pytest.raises(ValueError, match="diameter_m"):
            calculate_beamwidth_3db(0.0, 12.0)

    def test_rejects_zero_frequency(self):
        with pytest.raises(ValueError, match="frequency_ghz"):
            calculate_beamwidth_3db(1.2, 0.0)


class TestCalculatePointingLoss:
    def test_zero_error_gives_zero_loss(self):
        assert calculate_pointing_loss(0.0, 1.458) == 0.0

    def test_known_result(self):
        # loss = 12 * (0.1 / 1.458)^2 = 12 * 0.00469 = 0.0563
        result = calculate_pointing_loss(0.1, 1.458)
        assert result == pytest.approx(0.056, abs=0.001)

    def test_pointing_at_half_beamwidth_gives_3db(self):
        # При ошибке = 0.5 * beamwidth → loss = 12*(0.5)^2 = 3.0 дБ
        beamwidth = 2.0
        loss = calculate_pointing_loss(beamwidth / 2, beamwidth)
        assert loss == pytest.approx(3.0, abs=0.01)

    def test_larger_error_gives_larger_loss(self):
        loss_small = calculate_pointing_loss(0.1, 1.458)
        loss_large = calculate_pointing_loss(0.5, 1.458)
        assert loss_large > loss_small

    def test_rejects_error_beyond_valid_range(self):
        # 0.7 * beamwidth — граница применимости формулы Гаусса
        with pytest.raises(ValueError, match="main lobe"):
            calculate_pointing_loss(1.1, 1.458)  # > 0.7 * 1.458

    def test_rejects_negative_error(self):
        with pytest.raises(ValueError):
            calculate_pointing_loss(-0.1, 1.458)


class TestCalculateMaxPointingError:
    def test_known_result(self):
        # θ_max = 1.46 * sqrt(0.1/12) = 1.46 * 0.0913 = 0.133°
        result = calculate_max_pointing_error(1.46, 0.1)
        assert result == pytest.approx(0.133, abs=0.005)

    def test_wider_beam_allows_larger_error(self):
        error_narrow = calculate_max_pointing_error(1.0, 0.1)
        error_wide = calculate_max_pointing_error(2.0, 0.1)
        assert error_wide > error_narrow

    def test_larger_loss_budget_allows_larger_error(self):
        error_tight = calculate_max_pointing_error(1.46, 0.05)
        error_loose = calculate_max_pointing_error(1.46, 0.5)
        assert error_loose > error_tight

    def test_consistency_with_pointing_loss(self):
        # max_error при loss=0.1 → pointing_loss(max_error) ≈ 0.1
        beamwidth = 1.46
        max_error = calculate_max_pointing_error(beamwidth, 0.1)
        recovered_loss = calculate_pointing_loss(max_error, beamwidth)
        assert recovered_loss == pytest.approx(0.1, abs=0.005)