import pytest

from app.application.calculate_link_budget import CalculateLinkBudget
from app.domain.antenna import Antenna
from app.domain.earth_station import EarthStation, GroundLocation, ReceiveChain, TransmitChain
from app.domain.link_budget import Downlink, LinkBudget, Uplink
from app.domain.propagation import (
    LinkGeometry,
    PathLoss,
    PropagationConditions,
    SimplifiedItuModel,
)
from app.domain.satellite import Satellite
from app.domain.units import Angle, Distance, Frequency, Power, Temperature
from app.domain.waveform import Dvbs2Catalog, Waveform
from app.schemas.link_budget import LinkBudgetRequest


def clear(fspl_db: float) -> PathLoss:
    """Free-space loss only, no atmosphere."""
    return PathLoss(fspl_db, 0.0, 0.0, 0.0)


class FixedLossModel:
    """A stand-in propagation model (Strategy) that returns a fixed loss — no physics."""

    def __init__(self, loss: PathLoss) -> None:
        self.loss = loss

    def path_loss(self, frequency, geometry, site, conditions, antenna) -> PathLoss:
        return self.loss


@pytest.fixture
def station():
    return EarthStation(
        GroundLocation(55.75, 37.62, Distance(200)),
        TransmitChain(Power(100), 1.5, Antenna(Distance(3.7))),
        ReceiveChain(Antenna(Distance(1.8)), 1.2, 0.5, Temperature(35.0)),
    )


@pytest.fixture
def satellite():
    return Satellite(longitude_deg=51.5, eirp_dbw=50.0, g_over_t_db_k=3.0)


def build(station, satellite, model, geometry=None):
    waveform = Waveform(Dvbs2Catalog().get("QPSK", "3/4"), Frequency.from_mhz(36))
    return LinkBudget(
        Uplink(station, satellite, Frequency.from_ghz(14)),
        Downlink(station, satellite, Frequency.from_ghz(12)),
        waveform,
        PropagationConditions(99.9, "K"),
        model,
        geometry,
    )


class TestLinkLegs:
    def test_uplink_uses_station_eirp_and_satellite_g_over_t(self, station, satellite):
        leg = Uplink(station, satellite, Frequency.from_ghz(14))
        assert leg.eirp_dbw() == pytest.approx(71.32, abs=0.01)
        assert leg.g_over_t_db_k(clear(200)) == 3.0

    def test_downlink_uses_satellite_eirp_and_station_g_over_t(self, station, satellite):
        leg = Downlink(station, satellite, Frequency.from_ghz(12))
        assert leg.eirp_dbw() == 50.0
        assert leg.g_over_t_db_k(clear(200)) == pytest.approx(23.21, abs=0.01)


class TestRainSkyNoise:
    def test_rain_lowers_downlink_g_over_t(self, station, satellite):
        leg = Downlink(station, satellite, Frequency.from_ghz(12))
        clear_sky = leg.g_over_t_db_k(clear(200))
        raining = leg.g_over_t_db_k(PathLoss(200.0, 0.2, 3.0, 3.2, cloud_db=0.4))
        assert raining < clear_sky - 1.0

    def test_rain_does_not_affect_uplink_g_over_t(self, station, satellite):
        leg = Uplink(station, satellite, Frequency.from_ghz(14))
        assert leg.g_over_t_db_k(PathLoss(200.0, 0.2, 3.0, 3.2)) == satellite.g_over_t_db_k

    def test_gases_alone_do_not_change_noise(self, station, satellite):
        leg = Downlink(station, satellite, Frequency.from_ghz(12))
        assert leg.g_over_t_db_k(PathLoss(200.0, 0.5, 0.0, 0.5)) == pytest.approx(
            leg.g_over_t_db_k(clear(200))
        )

    def test_rain_degrades_downlink_cn_beyond_the_attenuation(self, station, satellite):
        base = build(station, satellite, FixedLossModel(clear(200))).calculate().downlink.cn_db
        rainy = build(
            station, satellite, FixedLossModel(PathLoss(200.0, 0.0, 3.0, 3.0))
        ).calculate().downlink.cn_db
        # потеря 3 дБ на трассе + рост шумовой температуры неба → падение больше 3 дБ
        assert base - rainy > 3.0 + 0.5


class TestLinkBudget:
    def test_with_fixed_loss_model(self, station, satellite):
        model = FixedLossModel(clear(200.0))
        result = build(station, satellite, model).calculate()
        # up: 71.32 - 200 + 3 + 228.6 - 75.56 = 27.36 dB
        assert result.uplink.cn_db == pytest.approx(27.36, abs=0.02)
        # down: 50 - 200 + 23.21 + 228.6 - 75.56 = 26.25 dB
        assert result.downlink.cn_db == pytest.approx(26.25, abs=0.02)
        assert result.cn_db < min(result.uplink.cn_db, result.downlink.cn_db)

    def test_more_path_loss_gives_less_margin(self, station, satellite):
        low = build(station, satellite, FixedLossModel(clear(200))).calculate()
        high = build(station, satellite, FixedLossModel(clear(205))).calculate()
        assert high.link_margin_db < low.link_margin_db

    def test_viability_follows_margin(self, station, satellite):
        ok = build(station, satellite, FixedLossModel(clear(200))).calculate()
        bad = build(station, satellite, FixedLossModel(clear(260))).calculate()
        assert ok.is_viable and not bad.is_viable

    def test_uses_given_geometry(self, station, satellite):
        geometry = LinkGeometry(Angle(40), Distance.from_km(37000))
        result = build(station, satellite, SimplifiedItuModel(), geometry).calculate()
        assert result.geometry is geometry

    def test_unusable_geometry_rejected(self, station, satellite):
        geometry = LinkGeometry(Angle(2), Distance.from_km(41000))
        with pytest.raises(ValueError, match="minimum"):
            build(station, satellite, SimplifiedItuModel(), geometry).calculate()


class TestUseCaseWithInjectedModel:
    def test_use_case_uses_injected_propagation_model(self, request_data):
        use_case = CalculateLinkBudget(FixedLossModel(PathLoss(200.0, 1.0, 2.0, 3.0)), Dvbs2Catalog())
        response = use_case.execute(LinkBudgetRequest(**request_data))
        assert response.uplink.path.total_path_loss_db == 203.0
        assert response.downlink.path.rain_loss_db == 2.0
