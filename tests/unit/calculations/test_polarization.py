import pytest
from app.calculations.polarization import (
    calculate_polarization_loss,
    calculate_cross_pol_isolation,
    calculate_polarization_result,
    PolarizationResult,
)


class TestCalculatePolarizationLoss:
    def test_zero_error_gives_zero_loss(self):
        assert calculate_polarization_loss(0.0) == 0.0

    def test_known_result_10_degrees(self):
        # loss = -20 * log10(cos(10°)) = -20 * log10(0.9848) = 0.131
        result = calculate_polarization_loss(10.0)
        assert result == pytest.approx(0.133, abs=0.001)

    def test_45_degrees_gives_3db(self):
        # cos(45°) = 0.7071 → -20*log10(0.7071) = 3.01 дБ
        result = calculate_polarization_loss(45.0)
        assert result == pytest.approx(3.01, abs=0.01)

    def test_small_error_negligible_loss(self):
        # 5° → 0.033 дБ — практически незаметно
        result = calculate_polarization_loss(5.0)
        assert result < 0.05

    def test_larger_error_gives_larger_loss(self):
        loss_10 = calculate_polarization_loss(10.0)
        loss_20 = calculate_polarization_loss(20.0)
        loss_45 = calculate_polarization_loss(45.0)
        assert loss_10 < loss_20 < loss_45

    def test_rejects_above_90_degrees(self):
        with pytest.raises(ValueError):
            calculate_polarization_loss(90.0)

    def test_rejects_negative_error(self):
        with pytest.raises(ValueError):
            calculate_polarization_loss(-1.0)

    @pytest.mark.parametrize("error_deg,expected_loss", [
        (0.0,  0.000),
        (5.0,  0.033),
        (10.0, 0.131),
        (20.0, 0.543),
        (45.0, 3.010),
    ])
    def test_parametrized_known_results(self, error_deg, expected_loss):
        result = calculate_polarization_loss(error_deg)
        assert result == pytest.approx(expected_loss, abs=0.005)


class TestCalculateCrossPolIsolation:
    def test_small_error_high_isolation(self):
        # Малая ошибка → высокая изоляция
        xpi = calculate_cross_pol_isolation(5.0)
        assert xpi > 20.0

    def test_larger_error_lower_isolation(self):
        xpi_5 = calculate_cross_pol_isolation(5.0)
        xpi_10 = calculate_cross_pol_isolation(10.0)
        xpi_20 = calculate_cross_pol_isolation(20.0)
        assert xpi_5 > xpi_10 > xpi_20

    def test_rejects_zero_error(self):
        # tan(0) = 0, log10(0) = -inf
        with pytest.raises(ValueError):
            calculate_cross_pol_isolation(0.0)


class TestCalculatePolarizationResult:
    def test_returns_polarization_result_dataclass(self):
        result = calculate_polarization_result(10.0)
        assert isinstance(result, PolarizationResult)

    def test_zero_error_gives_perfect_isolation(self):
        result = calculate_polarization_result(0.0)
        assert result.polarization_loss_db == 0.0
        assert result.cross_pol_isolation_db == 999.0

    def test_nonzero_error_has_finite_isolation(self):
        result = calculate_polarization_result(10.0)
        assert result.cross_pol_isolation_db < 999.0
        assert result.cross_pol_isolation_db > 0.0

    def test_consistency_loss_and_xpi(self):
        # Большая ошибка → больше потери + меньше изоляция
        result_small = calculate_polarization_result(5.0)
        result_large = calculate_polarization_result(20.0)
        assert result_large.polarization_loss_db > result_small.polarization_loss_db
        assert result_large.cross_pol_isolation_db < result_small.cross_pol_isolation_db