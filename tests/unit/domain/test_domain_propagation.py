import math

import itur
import pytest
from itur.models import itu838

from app.domain.antenna import Antenna
from app.domain.earth_station import GroundLocation
from app.domain.propagation import (
    ItuPropagationModel,
    LinkGeometry,
    PathLoss,
    PropagationConditions,
)
from app.domain.satellite import Satellite
from app.domain.units import Angle, Distance, Frequency

SAT = Satellite(longitude_deg=51.5, eirp_dbw=50, g_over_t_db_k=3)
MOSCOW = GroundLocation(55.75, 37.62, Distance(200))
DISH = Antenna(Distance(1.8), 0.65)
F12 = Frequency.from_ghz(12)


@pytest.fixture
def geometry():
    return LinkGeometry.between(MOSCOW, SAT)


class TestLinkGeometry:
    def test_between_station_and_satellite(self, geometry):
        # эталон: PROJ → ECEF → ENU
        assert geometry.elevation.degrees == pytest.approx(25.286154, abs=1e-5)
        assert geometry.azimuth is not None
        assert geometry.azimuth.degrees == pytest.approx(163.34699, abs=1e-4)
        assert geometry.slant_range.km == pytest.approx(39035.351, abs=0.01)
        assert geometry.propagation_delay_ms == pytest.approx(130.208, abs=0.001)

    def test_sub_satellite_point(self):
        geo = LinkGeometry.between(GroundLocation(0, 51.5), SAT)
        assert geo.elevation.degrees == pytest.approx(90.0)
        assert geo.slant_range.km == pytest.approx(35786, abs=0.01)

    def test_manual_geometry_has_no_azimuth(self):
        geo = LinkGeometry(Angle(40), Distance.from_km(37000))
        assert geo.azimuth is None
        assert geo.propagation_delay_ms == pytest.approx(123.4, abs=0.1)

    def test_usable_geometry_passes(self):
        LinkGeometry(Angle(25), Distance.from_km(39000)).ensure_usable()

    def test_below_horizon(self):
        with pytest.raises(ValueError, match="below the horizon"):
            LinkGeometry(Angle(-3), Distance.from_km(41000)).ensure_usable()

    def test_below_model_minimum(self):
        with pytest.raises(ValueError, match="minimum"):
            LinkGeometry(Angle(3), Distance.from_km(41000)).ensure_usable()


class TestPathLoss:
    def test_total_is_fspl_plus_combined_atmosphere(self):
        loss = PathLoss(fspl_db=205.0, gaseous_db=0.2, rain_db=1.0, atmospheric_total_db=1.5)
        assert loss.total_db == pytest.approx(206.5)

    def test_cloud_and_scintillation_default_to_zero(self):
        loss = PathLoss(205.0, 0.2, 1.0, 1.2)
        assert loss.cloud_db == 0.0 and loss.scintillation_db == 0.0


class TestItuPropagationModel:
    model = ItuPropagationModel()

    def loss(self, geometry, conditions=None, frequency=F12, site=MOSCOW, antenna=DISH):
        return self.model.path_loss(frequency, geometry, site, conditions or PropagationConditions(99.9), antenna)

    def test_matches_itur_library_directly(self, geometry):
        loss = self.loss(geometry)
        ag, ac, ar, as_, at = itur.atmospheric_attenuation_slant_path(
            55.75, 37.62, 12.0, geometry.elevation.degrees, 0.1, 1.8,
            hs=0.2, eta=0.65, tau=45.0, return_contributions=True,
        )
        assert loss.gaseous_db == pytest.approx(float(ag.value))
        assert loss.cloud_db == pytest.approx(float(ac.value))
        assert loss.rain_db == pytest.approx(float(ar.value))
        assert loss.scintillation_db == pytest.approx(float(as_.value))
        assert loss.atmospheric_total_db == pytest.approx(float(at.value))

    def test_moscow_12ghz_99_9(self, geometry):
        loss = self.loss(geometry)
        assert loss.fspl_db == pytest.approx(205.86, abs=0.01)
        assert 1.0 < loss.rain_db < 3.0  # ~1.7 dB для Москвы, Ku-диапазон
        assert 0.1 < loss.gaseous_db < 0.4

    def test_combination_follows_p618(self, geometry):
        loss = self.loss(geometry)
        expected = loss.gaseous_db + math.hypot(loss.rain_db + loss.cloud_db, loss.scintillation_db)
        assert loss.atmospheric_total_db == pytest.approx(expected, abs=1e-6)

    def test_rain_grows_with_frequency(self, geometry):
        assert self.loss(geometry, frequency=Frequency.from_ghz(4)).rain_db < self.loss(
            geometry, frequency=Frequency.from_ghz(14)
        ).rain_db

    def test_higher_availability_costs_more(self, geometry):
        assert self.loss(geometry, PropagationConditions(99.0)).rain_db < self.loss(
            geometry, PropagationConditions(99.99)
        ).rain_db

    def test_tropics_rain_more_than_moscow(self, geometry):
        tropics = GroundLocation(1.3, 103.8, Distance(10))  # тропики
        geo = LinkGeometry(geometry.elevation, geometry.slant_range)
        assert self.loss(geo, site=tropics).rain_db > 2 * self.loss(geo).rain_db

    def test_bigger_antenna_reduces_scintillation(self, geometry):
        small = self.loss(geometry, antenna=Antenna(Distance(0.6), 0.65))
        large = self.loss(geometry, antenna=Antenna(Distance(4.5), 0.65))
        assert large.scintillation_db < small.scintillation_db

    def test_polarization_tilt_changes_rain(self, geometry):
        horizontal = self.loss(geometry, PropagationConditions(99.9, polarization_tilt_deg=0.0))
        vertical = self.loss(geometry, PropagationConditions(99.9, polarization_tilt_deg=90.0))
        assert horizontal.rain_db > vertical.rain_db  # горизонтальная поляризация ослабляется сильнее

    def test_western_hemisphere_station(self):
        geo = LinkGeometry(Angle(40), Distance.from_km(37500))
        west = self.loss(geo, site=GroundLocation(30.0, -60.0, Distance(0)))
        assert west.rain_db > 0

    @pytest.mark.parametrize("availability", [90.0, 94.9, 99.9995])
    def test_availability_outside_model_range(self, geometry, availability):
        with pytest.raises(ValueError, match="availability_pct"):
            self.loss(geometry, PropagationConditions(availability))


class TestItuRainCoefficients:
    """ITU-R P.838-3 published coefficients at 12 GHz (independent of our code)."""

    def test_horizontal_polarization(self):
        k, alpha = itu838.rain_specific_attenuation_coefficients(12.0, 0.0, 0.0)
        assert float(k) == pytest.approx(0.02386, abs=1e-5)
        assert float(alpha) == pytest.approx(1.1825, abs=1e-4)

    def test_vertical_polarization(self):
        k, alpha = itu838.rain_specific_attenuation_coefficients(12.0, 0.0, 90.0)
        assert float(k) == pytest.approx(0.02455, abs=1e-5)
        assert float(alpha) == pytest.approx(1.1216, abs=1e-4)


class TestRainDepolarizationOutsideItsRange:
    def test_a_c_band_downlink_does_not_fail_and_equals_the_4_ghz_value(self):
        from app.domain.earth_station import GroundLocation
        from app.domain.propagation import ItuPropagationModel, LinkGeometry, PropagationConditions
        from app.domain.satellite import Satellite
        from app.domain.units import Frequency

        model = ItuPropagationModel()
        geometry = LinkGeometry.between(
            GroundLocation(5.0, 35.0), Satellite(longitude_deg=42.0, eirp_dbw=50.0, g_over_t_db_k=2.0)
        )
        conditions = PropagationConditions(99.9)
        at_3_9 = model.rain_cross_polar_discrimination_db(Frequency.from_ghz(3.9), geometry, conditions, 0.5)
        at_4 = model.rain_cross_polar_discrimination_db(Frequency.from_ghz(4.0), geometry, conditions, 0.5)
        assert at_3_9 == at_4 and at_3_9 > 0
