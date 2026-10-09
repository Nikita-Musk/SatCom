import math

import pytest

from app.calculations.fspl import calculate_fspl
from app.domain.antenna import Antenna
from app.domain.antenna_pattern import ItuS465Pattern, ItuS580Pattern
from app.domain.earth_station import EarthStation, GroundLocation, ReceiveChain, TransmitChain
from app.domain.interference import (
    AdjacentSatelliteInterference,
    CrossPolarReuse,
    FixedInterference,
)
from app.domain.link_budget import Downlink, LinkBudget, Uplink
from app.domain.propagation import (
    ItuPropagationModel,
    LinkGeometry,
    PathLoss,
    PropagationConditions,
)
from app.domain.satellite import Satellite
from app.domain.units import Distance, Frequency, Power, Temperature
from app.domain.waveform import Dvbs2Catalog, Waveform

C = 299792458.0
F12 = Frequency.from_ghz(12)


class FixedLossModel:
    """Real free-space loss, no atmosphere; optional fixed rain loss and a fixed rain XPD."""

    def __init__(self, rain_xpd_db: float = math.inf, rain_db: float = 0.0) -> None:
        self.rain_xpd_db = rain_xpd_db
        self.rain_db = rain_db

    def path_loss(self, frequency, geometry, site, conditions, antenna) -> PathLoss:
        fspl = calculate_fspl(frequency.ghz, geometry.slant_range.km)
        return PathLoss(fspl, 0.0, self.rain_db, self.rain_db)

    def rain_cross_polar_discrimination_db(self, frequency, geometry, conditions, rain_attenuation_db) -> float:
        return self.rain_xpd_db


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


def budget(station, satellite, sources, model=None, bandwidth_mhz=36.0, pattern=None):
    waveform = Waveform(Dvbs2Catalog().get("QPSK", "3/4"), Frequency.from_mhz(bandwidth_mhz))
    return LinkBudget(
        Uplink(station, satellite, Frequency.from_ghz(14)),
        Downlink(station, satellite, F12),
        waveform,
        PropagationConditions(99.9),
        model or FixedLossModel(),
        None,
        tuple(sources),
        pattern,
    ).calculate()


def contribution(result, name):
    return next(c for c in result.contributions if c.name == name)


class TestFixedInterferenceBandwidth:
    def test_default_bandwidth_is_the_carrier_band(self, station, satellite):
        c = contribution(budget(station, satellite, [FixedInterference("X", 20.0)]), "X")
        assert c.cn_db == pytest.approx(20.0)
        assert c.overlap_fraction == 1.0

    def test_wider_interferer_is_diluted(self, station, satellite):
        wide = FixedInterference("X", 20.0, Frequency.from_mhz(72))
        c = contribution(budget(station, satellite, [wide]), "X")
        assert c.overlap_fraction == pytest.approx(0.5)
        assert c.cn_db == pytest.approx(20.0 + 3.01, abs=0.01)

    def test_partial_overlap_by_frequency_offset(self, station, satellite):
        shifted = FixedInterference("X", 20.0, Frequency.from_mhz(36), center_offset_hz=18e6)
        c = contribution(budget(station, satellite, [shifted]), "X")
        assert c.overlap_fraction == pytest.approx(0.5)
        assert c.cn_db == pytest.approx(23.01, abs=0.01)

    def test_interferer_outside_the_band_does_not_count(self, station, satellite):
        base = budget(station, satellite, [])
        far = FixedInterference("Far", 5.0, Frequency.from_mhz(10), center_offset_hz=100e6)
        result = budget(station, satellite, [far])
        c = contribution(result, "Far")
        assert c.cn_db is None and c.overlap_fraction == 0.0
        assert result.cn_db == pytest.approx(base.cn_db)

    def test_narrower_interferer_inside_the_band_is_not_reduced(self, station, satellite):
        narrow = FixedInterference("X", 20.0, Frequency.from_mhz(5), center_offset_hz=3e6)
        assert contribution(budget(station, satellite, [narrow]), "X").cn_db == pytest.approx(20.0)

    def test_wider_interferer_hurts_less_than_a_full_overlap(self, station, satellite):
        full = budget(station, satellite, [FixedInterference("X", 18.0)]).cn_db
        wide = budget(station, satellite, [FixedInterference("X", 18.0, Frequency.from_mhz(108))]).cn_db
        assert wide > full


class TestAdjacentSatellite:
    def expected_c_over_i(self, station, theta_deg, d_wanted, d_adjacent):
        antenna = station.receive.antenna
        g_main = antenna.gain_dbi(F12)
        # D/λ = 72 ≥ 50 → S.580-6: 29 − 25·log10(φ) для φ между φmin (1.39°) и 20°
        g_off = 29 - 25 * math.log10(theta_deg)
        return (g_main - g_off) + 20 * math.log10(d_adjacent / d_wanted)

    def test_matches_hand_calculation(self, station, satellite):
        neighbour = AdjacentSatelliteInterference("ASI", 53.5, 50.0)
        c = contribution(budget(station, satellite, [neighbour]), "ASI")
        expected = self.expected_c_over_i(station, 2.158756, 39035.351, 39070.1707)
        assert c.cn_db == pytest.approx(expected, abs=0.01)
        assert c.cn_db == pytest.approx(24.57, abs=0.02)
        assert "2.16°" in c.note

    def test_stronger_neighbour_lowers_c_over_i_one_for_one(self, station, satellite):
        weak = contribution(budget(station, satellite, [AdjacentSatelliteInterference("A", 53.5, 45.0)]), "A").cn_db
        strong = contribution(budget(station, satellite, [AdjacentSatelliteInterference("A", 53.5, 55.0)]), "A").cn_db
        assert weak - strong == pytest.approx(10.0)

    def test_wider_orbital_spacing_gives_better_isolation(self, station, satellite):
        near = contribution(budget(station, satellite, [AdjacentSatelliteInterference("A", 53.5, 50.0)]), "A").cn_db
        far = contribution(budget(station, satellite, [AdjacentSatelliteInterference("A", 57.5, 50.0)]), "A").cn_db
        assert far > near + 8  # 25·log10(4) ≈ 15 дБ по огибающей, минус пересчёт угла

    def test_orthogonal_polarization_uses_cross_polar_pattern(self, station, satellite):
        co = contribution(budget(station, satellite, [AdjacentSatelliteInterference("A", 53.5, 50.0)]), "A").cn_db
        cross = contribution(
            budget(station, satellite, [AdjacentSatelliteInterference("A", 53.5, 50.0, orthogonal_polarization=True)]),
            "A",
        ).cn_db
        # S.731: 23 − 20·log10(2.1588) = 16.31 дБи против 20.66 дБи (S.580)
        assert cross - co == pytest.approx((29 - 25 * math.log10(2.158756)) - (23 - 20 * math.log10(2.158756)), abs=0.02)

    def test_s465_envelope_is_3db_looser_than_s580(self, station, satellite):
        neighbour = AdjacentSatelliteInterference("A", 53.5, 50.0)
        s580 = contribution(budget(station, satellite, [neighbour], pattern=ItuS580Pattern()), "A").cn_db
        s465 = contribution(budget(station, satellite, [neighbour], pattern=ItuS465Pattern()), "A").cn_db
        assert s580 - s465 == pytest.approx(3.0, abs=0.01)

    def test_neighbour_bandwidth_dilutes_interference(self, station, satellite):
        same = contribution(budget(station, satellite, [AdjacentSatelliteInterference("A", 53.5, 50.0)]), "A").cn_db
        wide = contribution(
            budget(station, satellite, [AdjacentSatelliteInterference("A", 53.5, 50.0, Frequency.from_mhz(72))]), "A"
        ).cn_db
        assert wide - same == pytest.approx(3.01, abs=0.01)

    def test_lowers_total_cn(self, station, satellite):
        base = budget(station, satellite, [])
        with_asi = budget(station, satellite, [AdjacentSatelliteInterference("A", 53.5, 50.0)])
        assert with_asi.cn_db < base.cn_db

    def test_below_horizon(self, station, satellite):
        with pytest.raises(ValueError, match="below the horizon"):
            budget(station, satellite, [AdjacentSatelliteInterference("A", -150.0, 50.0)])

    def test_same_longitude_as_the_wanted_satellite(self, station, satellite):
        with pytest.raises(ValueError, match="same longitude"):
            budget(station, satellite, [AdjacentSatelliteInterference("A", 51.5, 50.0)])

    def test_validation(self):
        with pytest.raises(ValueError):
            AdjacentSatelliteInterference(" ", 53.5, 50.0)
        with pytest.raises(ValueError):
            AdjacentSatelliteInterference("A", 200.0, 50.0)


class TestCrossPolarReuse:
    def test_clear_sky_two_equal_terms(self, station, satellite):
        result = budget(station, satellite, [CrossPolarReuse(30.0, 30.0)])
        # 1/XPD = 2·10^-3 → 26.99 дБ
        for name in ("Кросс-поляризация (Uplink)", "Кросс-поляризация (Downlink)"):
            assert contribution(result, name).cn_db == pytest.approx(26.99, abs=0.01)

    def test_rain_xpd_adds_a_third_term(self, station, satellite):
        model = FixedLossModel(rain_xpd_db=30.0, rain_db=2.0)
        result = budget(station, satellite, [CrossPolarReuse(30.0, 30.0)], model)
        assert contribution(result, "Кросс-поляризация (Downlink)").cn_db == pytest.approx(25.23, abs=0.01)

    def test_better_antenna_gives_better_isolation(self, station, satellite):
        poor = budget(station, satellite, [CrossPolarReuse(25.0, 30.0)])
        good = budget(station, satellite, [CrossPolarReuse(35.0, 30.0)])
        assert contribution(good, "Кросс-поляризация (Downlink)").cn_db > contribution(
            poor, "Кросс-поляризация (Downlink)"
        ).cn_db

    def test_lowers_total_cn(self, station, satellite):
        assert budget(station, satellite, [CrossPolarReuse()]).cn_db < budget(station, satellite, []).cn_db

    def test_with_real_itu_rain_model(self, station, satellite):
        geometry = LinkGeometry.between(station.location, satellite)
        waveform = Waveform(Dvbs2Catalog().get("QPSK", "3/4"), Frequency.from_mhz(36))
        result = LinkBudget(
            Uplink(station, satellite, Frequency.from_ghz(14)),
            Downlink(station, satellite, F12),
            waveform,
            PropagationConditions(99.9),
            ItuPropagationModel(),
            geometry,
            (CrossPolarReuse(30.0, 30.0),),
        ).calculate()
        down = contribution(result, "Кросс-поляризация (Downlink)")
        # дождь на 12 ГГц в Москве ≈ 1.66 дБ → XPD дождя ≈ 26.6 дБ → 1/XPD = 2·10^-3 + 2.19·10^-3
        assert down.cn_db == pytest.approx(23.8, abs=0.2)
        assert "дождь" in down.note

    def test_station_antenna_validation(self):
        with pytest.raises(ValueError):
            CrossPolarReuse(float("nan"), 30.0)
