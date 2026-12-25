import pytest

from app.domain.units import Frequency
from app.domain.waveform import Dvbs2Catalog, Waveform


@pytest.fixture
def catalog():
    return Dvbs2Catalog()


class TestDvbs2Catalog:
    def test_has_28_modcods(self, catalog):
        assert len(catalog.all()) == 28

    def test_get(self, catalog):
        modcod = catalog.get("QPSK", "3/4")
        assert modcod.ideal_es_n0_db == 4.03
        assert modcod.spectral_efficiency == pytest.approx(1.487473)
        assert modcod.required_eb_n0_db == pytest.approx(2.3056, abs=0.001)

    def test_unknown_raises_value_error(self, catalog):
        with pytest.raises(ValueError, match="Unknown modulation/FEC"):
            catalog.get("QPSK", "7/8")

    def test_required_eb_n0_increases_with_order_at_same_rate(self, catalog):
        values = [catalog.get(m, "3/4").required_eb_n0_db for m in ("QPSK", "8PSK", "16APSK", "32APSK")]
        assert values == sorted(values)


class TestWaveform:
    @pytest.fixture
    def waveform(self, catalog):
        return Waveform(catalog.get("QPSK", "3/4"), Frequency.from_mhz(36), 0.20, 1.0)

    def test_rates(self, waveform):
        assert waveform.symbol_rate_sps == pytest.approx(30e6)
        assert waveform.bit_rate_bps == pytest.approx(44.624e6, rel=1e-4)

    def test_eb_n0(self, waveform):
        # C/N0 = 90 dBHz; R = 44.624 Mbps = 76.50 dBHz → 13.50 dB
        assert waveform.eb_n0_db(90.0) == pytest.approx(13.50, abs=0.01)

    def test_margin(self, waveform):
        assert waveform.link_margin_db(10.0) == pytest.approx(10.0 - 2.3056 - 1.0, abs=0.001)

    @pytest.mark.parametrize("roll_off", [0.0, 0.5])
    def test_invalid_roll_off(self, catalog, roll_off):
        with pytest.raises(ValueError):
            Waveform(catalog.get("QPSK", "3/4"), Frequency.from_mhz(36), roll_off)
