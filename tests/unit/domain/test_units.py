import math

import pytest

from app.domain.units import Angle, Distance, Frequency, Power, Temperature


class TestFrequency:
    def test_ghz_roundtrip(self):
        f = Frequency.from_ghz(12.5)
        assert f.hz == 12.5e9
        assert f.ghz == pytest.approx(12.5)
        assert f.mhz == pytest.approx(12500)

    def test_from_mhz(self):
        assert Frequency.from_mhz(36).hz == 36e6

    def test_ordering(self):
        assert Frequency.from_ghz(4) < Frequency.from_ghz(12)

    @pytest.mark.parametrize("hz", [0.0, -1.0, float("nan"), float("inf")])
    def test_invalid(self, hz):
        with pytest.raises(ValueError):
            Frequency(hz)

    def test_immutable(self):
        with pytest.raises(AttributeError):
            Frequency(1e9).hz = 2e9  # type: ignore[misc]


class TestPower:
    def test_watts_to_dbw(self):
        assert Power(100).dbw == pytest.approx(20.0)
        assert Power(1).dbw == pytest.approx(0.0)

    def test_dbw_roundtrip(self):
        assert Power.from_dbw(13.0).watts == pytest.approx(19.953, abs=0.001)
        assert Power.from_dbw(Power(7.5).dbw).watts == pytest.approx(7.5)

    @pytest.mark.parametrize("watts", [0.0, -5.0])
    def test_non_positive_rejected(self, watts):
        with pytest.raises(ValueError):
            Power(watts)

    def test_non_finite_dbw_rejected(self):
        with pytest.raises(ValueError):
            Power.from_dbw(float("nan"))


class TestDistance:
    def test_km_roundtrip(self):
        d = Distance.from_km(35786)
        assert d.meters == 35_786_000
        assert d.km == pytest.approx(35786)

    def test_zero_allowed_negative_rejected(self):
        assert Distance(0).km == 0
        with pytest.raises(ValueError):
            Distance(-1)


class TestAngle:
    def test_radians(self):
        assert Angle(180).radians == pytest.approx(math.pi)

    def test_negative_allowed(self):
        assert Angle(-5).degrees == -5

    def test_non_finite_rejected(self):
        with pytest.raises(ValueError):
            Angle(float("inf"))


class TestTemperature:
    def test_zero_allowed_negative_rejected(self):
        assert Temperature(0).kelvin == 0
        with pytest.raises(ValueError):
            Temperature(-1)
