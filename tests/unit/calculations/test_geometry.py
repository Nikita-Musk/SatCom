import math

import pytest
from pyproj import Transformer

from app.calculations.constants import BELINTERSAT_LON_DEG, GEO_ALTITUDE_KM
from app.calculations.geometry import calculate_link_geometry, polarization_skew_deg

_TO_ECEF = Transformer.from_crs("EPSG:4979", "EPSG:4978", always_xy=True)
_A_M = 6378137.0


def reference_look_angles(lat, lon, height_m, sat_lon, sat_alt_m=35786e3):
    """Independent computation: PROJ geodetic→ECEF, then rotation into East-North-Up."""
    x, y, z = _TO_ECEF.transform(lon, lat, height_m)
    r = _A_M + sat_alt_m
    dx = r * math.cos(math.radians(sat_lon)) - x
    dy = r * math.sin(math.radians(sat_lon)) - y
    dz = -z
    la, lo = math.radians(lat), math.radians(lon)
    east = -math.sin(lo) * dx + math.cos(lo) * dy
    north = -math.sin(la) * math.cos(lo) * dx - math.sin(la) * math.sin(lo) * dy + math.cos(la) * dz
    up = math.cos(la) * math.cos(lo) * dx + math.cos(la) * math.sin(lo) * dy + math.sin(la) * dz
    rng = math.sqrt(dx * dx + dy * dy + dz * dz)
    return math.degrees(math.asin(up / rng)), math.degrees(math.atan2(east, north)) % 360, rng / 1e3


def angle_difference(a, b):
    """Signed difference of two bearings in degrees, wrapped to [-180, 180)."""
    return (a - b + 180) % 360 - 180


class TestLinkGeometry:
    def test_sub_satellite_point(self):
        geo = calculate_link_geometry(0.0, BELINTERSAT_LON_DEG)
        assert geo.slant_range_km == pytest.approx(GEO_ALTITUDE_KM, abs=0.001)
        assert geo.elevation_deg == pytest.approx(90.0)

    def test_sub_satellite_delay(self):
        # 35786 km / c ≈ 119.37 ms
        geo = calculate_link_geometry(0.0, BELINTERSAT_LON_DEG)
        assert geo.propagation_delay_ms == pytest.approx(119.37, abs=0.01)

    @pytest.mark.parametrize(
        "lat, lon, alt_km, sat_lon, elevation, azimuth, slant_km",
        [
            # эталоны посчитаны независимо (PROJ → ECEF → ENU)
            (55.75, 37.62, 0.2, 51.5, 25.286154, 163.346990, 39035.351),
            (-33.9, 18.4, 0.05, 0.0, 45.944943, 329.164531, 37341.148),
            (40.0, -100.0, 0.3, -97.0, 43.651021, 175.335256, 37501.191),
        ],
    )
    def test_matches_independent_reference(self, lat, lon, alt_km, sat_lon, elevation, azimuth, slant_km):
        geo = calculate_link_geometry(lat, lon, sat_lon, station_alt_km=alt_km)
        assert geo.elevation_deg == pytest.approx(elevation, abs=1e-5)
        assert geo.azimuth_deg == pytest.approx(azimuth, abs=1e-5)
        assert geo.slant_range_km == pytest.approx(slant_km, abs=1e-3)

    @pytest.mark.parametrize("lat", [-70, -45, -10, 10, 30, 60, 75])
    @pytest.mark.parametrize("lon_offset", [-60, -25, 0, 25, 60])
    def test_grid_against_pyproj(self, lat, lon_offset):
        sat_lon = 51.5
        lon = sat_lon + lon_offset
        geo = calculate_link_geometry(lat, lon, sat_lon, station_alt_km=0.5)
        el, az, rng = reference_look_angles(lat, lon, 500.0, sat_lon)
        assert geo.elevation_deg == pytest.approx(el, abs=1e-6)
        assert geo.slant_range_km == pytest.approx(rng, abs=1e-6)
        if abs(lon_offset) > 0 or abs(lat) > 1:
            assert angle_difference(geo.azimuth_deg, az) == pytest.approx(0.0, abs=1e-6)

    def test_satellite_due_south_in_northern_hemisphere(self):
        assert calculate_link_geometry(40.0, 51.5, 51.5).azimuth_deg == pytest.approx(180.0)

    def test_satellite_due_north_in_southern_hemisphere(self):
        geo = calculate_link_geometry(-40.0, 51.5, 51.5)
        assert min(geo.azimuth_deg, 360 - geo.azimuth_deg) == pytest.approx(0.0, abs=1e-6)

    def test_satellite_to_the_west_of_equatorial_station(self):
        assert calculate_link_geometry(0.0, 80.0, 51.5).azimuth_deg == pytest.approx(270.0)

    def test_station_altitude_shortens_range(self):
        low = calculate_link_geometry(55.0, 37.0, 51.5, station_alt_km=0.0)
        high = calculate_link_geometry(55.0, 37.0, 51.5, station_alt_km=3.0)
        assert high.slant_range_km < low.slant_range_km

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

    def test_not_rounded(self):
        geo = calculate_link_geometry(55.75, 37.62, 51.5)
        assert geo.elevation_deg != round(geo.elevation_deg, 2)

    def test_far_side_of_earth_has_negative_elevation(self):
        assert calculate_link_geometry(0.0, BELINTERSAT_LON_DEG - 150).elevation_deg < 0

    @pytest.mark.parametrize("lat", [-90.1, 90.1])
    def test_invalid_latitude(self, lat):
        with pytest.raises(ValueError):
            calculate_link_geometry(lat, 0.0)

    @pytest.mark.parametrize("lon", [-180.1, 180.1])
    def test_invalid_longitude(self, lon):
        with pytest.raises(ValueError):
            calculate_link_geometry(0.0, lon)

    def test_negative_station_altitude_rejected(self):
        with pytest.raises(ValueError):
            calculate_link_geometry(0.0, 0.0, station_alt_km=-1.0)


class TestSatelliteSeparation:
    def test_same_satellite_has_zero_separation(self):
        from app.calculations.geometry import calculate_satellite_separation

        sep = calculate_satellite_separation(55.75, 37.62, 51.5, 51.5)
        assert sep.angle_deg == pytest.approx(0.0, abs=1e-6)
        assert sep.first_range_km == sep.second_range_km

    def test_equatorial_station_below_the_satellite(self):
        from app.calculations.geometry import calculate_satellite_separation

        # хорда дуги 2° на радиусе 42164 км, видимая с расстояния ~35788 км: ≈ 2.356°
        sep = calculate_satellite_separation(0.0, 51.5, 51.5, 53.5)
        assert sep.angle_deg == pytest.approx(2.356, abs=0.001)
        assert sep.first_range_km == pytest.approx(35786.0, abs=0.001)

    def test_moscow_two_degree_spacing(self):
        from app.calculations.geometry import calculate_satellite_separation

        sep = calculate_satellite_separation(55.75, 37.62, 51.5, 53.5, station_alt_km=0.2)
        assert sep.angle_deg == pytest.approx(2.1588, abs=0.001)

    def test_symmetric(self):
        from app.calculations.geometry import calculate_satellite_separation

        ab = calculate_satellite_separation(40.0, 30.0, 50.0, 55.0)
        ba = calculate_satellite_separation(40.0, 30.0, 55.0, 50.0)
        assert ab.angle_deg == pytest.approx(ba.angle_deg)
        assert ab.first_range_km == pytest.approx(ba.second_range_km)

    def test_grows_with_orbital_spacing(self):
        from app.calculations.geometry import calculate_satellite_separation

        two = calculate_satellite_separation(40.0, 30.0, 50.0, 52.0).angle_deg
        four = calculate_satellite_separation(40.0, 30.0, 50.0, 54.0).angle_deg
        assert four == pytest.approx(2 * two, rel=0.02)

    def test_invalid_longitude(self):
        from app.calculations.geometry import calculate_satellite_separation

        with pytest.raises(ValueError):
            calculate_satellite_separation(0.0, 0.0, 200.0, 10.0)


class TestPolarizationSkew:
    def test_it_is_zero_on_the_meridian_of_the_satellite(self):
        assert polarization_skew_deg(50.0, 30.0, 30.0) == pytest.approx(0.0, abs=1e-9)

    def test_it_follows_the_longitude_difference_and_the_latitude(self):
        # atan(sin 24° / tan 50°) = 18.84°; симметрично по долготе, одинаково в обоих полушариях
        assert polarization_skew_deg(50.0, 30.0, 54.0) == pytest.approx(18.84, abs=0.01)
        assert polarization_skew_deg(50.0, 30.0, 6.0) == pytest.approx(18.84, abs=0.01)
        assert polarization_skew_deg(-50.0, 30.0, 54.0) == pytest.approx(18.84, abs=0.01)

    def test_it_grows_towards_the_equator_and_the_antimeridian_is_handled(self):
        assert polarization_skew_deg(5.0, 3.0, 51.5) > 80.0
        assert polarization_skew_deg(50.0, 179.0, -179.0) == pytest.approx(polarization_skew_deg(50.0, 0.0, 2.0), abs=1e-6)

    def test_a_latitude_outside_the_globe_is_rejected(self):
        with pytest.raises(ValueError):
            polarization_skew_deg(91.0, 0.0, 10.0)
