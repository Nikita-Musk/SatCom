import pytest

from app.calculations.constants import BELINTERSAT_LON_DEG, GEO_ALTITUDE_KM
from app.calculations.geometry import calculate_link_geometry


class TestLinkGeometry:
    def test_sub_satellite_point(self):
        geo = calculate_link_geometry(0.0, BELINTERSAT_LON_DEG)
        assert geo.slant_range_km == pytest.approx(GEO_ALTITUDE_KM, abs=0.01)
        assert geo.elevation_deg == pytest.approx(90.0)

    def test_sub_satellite_delay(self):
        geo = calculate_link_geometry(0.0, BELINTERSAT_LON_DEG)
        # 35786 km / c ≈ 119.4 ms
        assert geo.propagation_delay_ms == pytest.approx(119.4, abs=0.1)

    def test_elevation_decreases_with_latitude(self):
        low = calculate_link_geometry(20.0, BELINTERSAT_LON_DEG)
        high = calculate_link_geometry(60.0, BELINTERSAT_LON_DEG)
        assert low.elevation_deg > high.elevation_deg
        assert low.slant_range_km < high.slant_range_km

    def test_symmetric_in_longitude_offset(self):
        east = calculate_link_geometry(40.0, BELINTERSAT_LON_DEG + 20)
        west = calculate_link_geometry(40.0, BELINTERSAT_LON_DEG - 20)
        assert east.elevation_deg == pytest.approx(west.elevation_deg)
        assert east.slant_range_km == pytest.approx(west.slant_range_km)

    def test_moscow(self):
        geo = calculate_link_geometry(55.75, 37.62, 51.5)
        assert geo.elevation_deg == pytest.approx(25.26, abs=0.05)
        assert geo.slant_range_km == pytest.approx(39042.4, abs=1.0)

    def test_far_side_of_earth_has_negative_elevation(self):
        geo = calculate_link_geometry(0.0, BELINTERSAT_LON_DEG - 150)
        assert geo.elevation_deg < 0

    @pytest.mark.parametrize("lat", [-90.1, 90.1])
    def test_invalid_latitude(self, lat):
        with pytest.raises(ValueError):
            calculate_link_geometry(lat, 0.0)

    @pytest.mark.parametrize("lon", [-180.1, 180.1])
    def test_invalid_longitude(self, lon):
        with pytest.raises(ValueError):
            calculate_link_geometry(0.0, lon)
