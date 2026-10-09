import pytest

from app.calculations.propagation import (
    calculate_atmospheric_loss,
    calculate_rain_loss,
)


class TestAtmosphericLoss:
    def test_zenith(self):
        assert calculate_atmospheric_loss(12.0, 90.0) == pytest.approx(0.07)

    def test_increases_at_low_elevation(self):
        assert calculate_atmospheric_loss(12.0, 10.0) > calculate_atmospheric_loss(12.0, 60.0)

    @pytest.mark.parametrize("elevation", [4.9, 90.1])
    def test_elevation_out_of_range(self, elevation):
        with pytest.raises(ValueError):
            calculate_atmospheric_loss(12.0, elevation)


class TestRainLoss:
    def test_increases_with_frequency(self):
        assert calculate_rain_loss(4.0, 30.0, "K") < calculate_rain_loss(12.0, 30.0, "K")

    def test_increases_with_rain_rate(self):
        assert calculate_rain_loss(12.0, 30.0, "A") < calculate_rain_loss(12.0, 30.0, "P")

    def test_higher_availability_costs_more(self):
        assert calculate_rain_loss(12.0, 30.0, "K", availability_pct=99.9) < calculate_rain_loss(
            12.0, 30.0, "K", availability_pct=99.99
        )

    def test_unknown_climate_zone(self):
        with pytest.raises(ValueError, match="Unknown climate zone"):
            calculate_rain_loss(12.0, 30.0, "Z")

    @pytest.mark.parametrize("elevation", [4.9, 90.1])
    def test_elevation_out_of_range(self, elevation):
        with pytest.raises(ValueError):
            calculate_rain_loss(12.0, elevation, "K")
