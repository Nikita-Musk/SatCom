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


class TestSymbolRateByModulation:
    def modem(self):
        from app.domain.modem import Modem
        from app.domain.waveform import ModCod

        return Modem(
            "M",
            "Acme",
            (ModCod("QPSK", "3/4", 1.4, 5.0), ModCod("32APSK", "3/4", 3.7, 12.7)),
            min_symbol_rate_sps=0.3e6,
            max_symbol_rate_sps=65e6,
            max_symbol_rate_by_modulation={"32APSK": 51e6},
        )

    def test_the_modulation_limit_applies_only_to_that_modulation(self):
        modem = self.modem()
        modem.check_symbol_rate(60e6, "QPSK")
        modem.check_symbol_rate(50e6, "32APSK")
        with pytest.raises(ValueError, match="for 32APSK"):
            modem.check_symbol_rate(60e6, "32APSK")

    def test_without_the_modulation_only_the_general_range_is_checked(self):
        self.modem().check_symbol_rate(60e6)

    def test_the_general_range_still_applies(self):
        with pytest.raises(ValueError):
            self.modem().check_symbol_rate(70e6, "QPSK")
        with pytest.raises(ValueError):
            self.modem().check_symbol_rate(0.1e6, "32APSK")

    def test_it_is_saved_and_read_back(self, db_session):
        from app.infrastructure.db.repository import SqlAlchemyModemRepository

        repo = SqlAlchemyModemRepository(db_session)
        saved = repo.save(self.modem())
        assert repo.get(saved.id).max_symbol_rate_by_modulation == {"32APSK": 51e6}

    def test_the_importer_reads_it(self):
        from app.infrastructure.modem_import import modem_from_dict

        modem = modem_from_dict(
            {
                "name": "N",
                "modcods": [{"modulation": "QPSK", "fec_rate": "3/4", "spectral_efficiency": 1.4, "required_es_n0_db": 5.0}],
                "max_symbol_rate_sps_by_modulation": {"64APSK": 43000000},
            }
        )
        assert modem.max_symbol_rate_by_modulation == {"64APSK": 43e6}
