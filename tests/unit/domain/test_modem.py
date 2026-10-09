import pytest

from app.domain.modem import Modem
from app.domain.waveform import ModCod


class TestModem:
    def test_is_a_modcod_catalog(self, synthetic_modem):
        assert synthetic_modem.get("QPSK", "3/4").ideal_es_n0_db == 6.0
        assert len(synthetic_modem.all()) == 2

    def test_unsupported_modcod_names_the_modem(self, synthetic_modem):
        with pytest.raises(ValueError, match="Test Modem"):
            synthetic_modem.get("16APSK", "3/4")

    def test_requires_modcods(self):
        with pytest.raises(ValueError, match="at least one"):
            Modem("X", "Y", ())

    def test_rejects_duplicate_modcods(self):
        with pytest.raises(ValueError, match="duplicate"):
            Modem("X", "Y", (ModCod("QPSK", "3/4", 1.4, 5.0), ModCod("QPSK", "3/4", 1.4, 5.1)))

    def test_rejects_empty_name(self):
        with pytest.raises(ValueError):
            Modem(" ", "Y", (ModCod("QPSK", "3/4", 1.4, 5.0),))

    def test_rejects_inverted_symbol_rate_range(self):
        with pytest.raises(ValueError):
            Modem("X", "Y", (ModCod("QPSK", "3/4", 1.4, 5.0),), None, 10e6, 1e6)

    def test_symbol_rate_check(self, synthetic_modem):
        synthetic_modem.check_symbol_rate(30e6)
        with pytest.raises(ValueError, match="outside the range"):
            synthetic_modem.check_symbol_rate(50e6)
        with pytest.raises(ValueError, match="outside the range"):
            synthetic_modem.check_symbol_rate(0.5e6)

    def test_no_symbol_rate_limits_means_any_rate(self):
        Modem("X", "Y", (ModCod("QPSK", "3/4", 1.4, 5.0),)).check_symbol_rate(1e9)
