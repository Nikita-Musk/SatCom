import pytest

from app.domain.antenna import Antenna
from app.domain.earth_station import GroundLocation, ReceiveChain, TransmitChain
from app.domain.satellite import Satellite
from app.domain.units import Distance, Frequency, Power, Temperature


class TestAntenna:
    def test_gain_matches_formula(self):
        # 20log(1.2) + 20log(12) + 10log(0.65) + 20.4 = 41.70 dBi
        gain = Antenna(Distance(1.2), 0.65).gain_dbi(Frequency.from_ghz(12))
        assert gain == pytest.approx(41.70, abs=0.01)

    def test_gain_grows_with_diameter_and_frequency(self):
        f = Frequency.from_ghz(12)
        assert Antenna(Distance(2.4)).gain_dbi(f) == pytest.approx(
            Antenna(Distance(1.2)).gain_dbi(f) + 6.02, abs=0.01
        )
        assert Antenna(Distance(1.2)).gain_dbi(Frequency.from_ghz(14)) > Antenna(
            Distance(1.2)
        ).gain_dbi(f)

    def test_beamwidth(self):
        assert Antenna(Distance(1.2)).beamwidth_3db_deg(Frequency.from_ghz(12)) == pytest.approx(
            1.458, abs=0.01
        )

    @pytest.mark.parametrize("diameter, efficiency", [(0.0, 0.65), (1.2, 0.0), (1.2, 1.5)])
    def test_invalid(self, diameter, efficiency):
        with pytest.raises(ValueError):
            Antenna(Distance(diameter), efficiency)


class TestGroundLocation:
    def test_valid(self):
        loc = GroundLocation(55.75, 37.62, Distance(200))
        assert loc.altitude.meters == 200

    @pytest.mark.parametrize("lat, lon", [(91, 0), (-91, 0), (0, 181), (0, -181)])
    def test_out_of_range(self, lat, lon):
        with pytest.raises(ValueError):
            GroundLocation(lat, lon)


class TestTransmitChain:
    def test_eirp(self):
        chain = TransmitChain(Power(10), 1.5, Antenna(Distance(1.2), 0.65))
        # 10 dBW + 41.70 dBi - 1.5 dB = 50.20 dBW
        assert chain.eirp_dbw(Frequency.from_ghz(12)) == pytest.approx(50.20, abs=0.01)

    def test_negative_loss_rejected(self):
        with pytest.raises(ValueError):
            TransmitChain(Power(10), -1.0, Antenna(Distance(1.2)))


class TestReceiveChain:
    @pytest.fixture
    def chain(self):
        return ReceiveChain(Antenna(Distance(1.8)), 1.2, 0.5, Temperature(35.0))

    def test_noise_temperatures(self, chain):
        assert chain.receiver_noise_temperature.kelvin == pytest.approx(92.29, abs=0.01)
        assert chain.system_noise_temperature.kelvin == pytest.approx(158.87, abs=0.05)

    def test_g_over_t(self, chain):
        # G = 45.22 dBi, T = 158.87 K → 45.22 - 22.01 = 23.21 dB/K
        assert chain.g_over_t_db_k(Frequency.from_ghz(12)) == pytest.approx(23.21, abs=0.01)

    def test_negative_noise_figure_rejected(self):
        with pytest.raises(ValueError):
            ReceiveChain(Antenna(Distance(1.8)), -1.0, 0.0, Temperature(35.0))


class TestSatellite:
    def test_defaults_to_geo(self):
        sat = Satellite(longitude_deg=51.5, eirp_dbw=50, g_over_t_db_k=3)
        assert sat.altitude.km == pytest.approx(35786)

    def test_invalid_longitude(self):
        with pytest.raises(ValueError):
            Satellite(longitude_deg=200, eirp_dbw=50, g_over_t_db_k=3)

    def test_non_finite_eirp_rejected(self):
        with pytest.raises(ValueError):
            Satellite(longitude_deg=0, eirp_dbw=float("nan"), g_over_t_db_k=3)
