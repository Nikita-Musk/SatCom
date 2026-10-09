import pytest

from app.domain.earth_station import GroundLocation
from app.domain.propagation import (
    LinkGeometry,
    PathLoss,
    PropagationConditions,
    SimplifiedItuModel,
)
from app.domain.satellite import Satellite
from app.domain.units import Angle, Distance, Frequency

SAT = Satellite(longitude_deg=51.5, eirp_dbw=50, g_over_t_db_k=3)
MOSCOW = GroundLocation(55.75, 37.62, Distance(200))


class TestLinkGeometry:
    def test_between_station_and_satellite(self):
        geo = LinkGeometry.between(MOSCOW, SAT)
        assert geo.elevation.degrees == pytest.approx(25.26, abs=0.01)
        assert geo.slant_range.km == pytest.approx(39042.4, abs=0.5)
        assert geo.propagation_delay_ms == pytest.approx(130.23, abs=0.05)

    def test_sub_satellite_point(self):
        geo = LinkGeometry.between(GroundLocation(0, 51.5), SAT)
        assert geo.elevation.degrees == pytest.approx(90.0)
        assert geo.slant_range.km == pytest.approx(35786, abs=0.01)

    def test_manual_geometry_delay(self):
        geo = LinkGeometry(Angle(40), Distance.from_km(37000))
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
    def test_total(self):
        assert PathLoss(205.0, 0.2, 0.8).total_db == pytest.approx(206.0)


class TestSimplifiedItuModel:
    def test_components(self):
        geo = LinkGeometry.between(MOSCOW, SAT)
        conditions = PropagationConditions(99.9, "K")
        loss = SimplifiedItuModel().path_loss(Frequency.from_ghz(12), geo, MOSCOW, conditions)
        assert loss.fspl_db == pytest.approx(205.86, abs=0.01)
        assert loss.atmospheric_db == pytest.approx(0.16, abs=0.01)
        assert loss.rain_db == pytest.approx(0.63, abs=0.01)

    def test_rain_grows_with_frequency(self):
        geo = LinkGeometry.between(MOSCOW, SAT)
        conditions = PropagationConditions(99.9, "K")
        model = SimplifiedItuModel()
        low = model.path_loss(Frequency.from_ghz(4), geo, MOSCOW, conditions)
        high = model.path_loss(Frequency.from_ghz(14), geo, MOSCOW, conditions)
        assert high.rain_db > low.rain_db
