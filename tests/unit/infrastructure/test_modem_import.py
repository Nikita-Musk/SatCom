import json

import pytest

from app.infrastructure.db.repository import SqlAlchemyModemRepository
from app.infrastructure.modem_import import import_modem_file, modem_from_dict

VALID = {
    "name": "Synthetic",
    "manufacturer": "Acme",
    "source": "unit test",
    "min_symbol_rate_sps": 1e6,
    "max_symbol_rate_sps": 40e6,
    "modcods": [
        {"modulation": "QPSK", "fec_rate": "3/4", "spectral_efficiency": 1.45, "required_es_n0_db": 6.0}
    ],
}


class TestModemFromDict:
    def test_valid(self):
        modem = modem_from_dict(VALID)
        assert modem.name == "Synthetic"
        assert modem.get("QPSK", "3/4").ideal_es_n0_db == 6.0
        assert modem.max_symbol_rate_sps == 40e6

    def test_optional_fields(self):
        data = {k: v for k, v in VALID.items() if k not in ("manufacturer", "source", "min_symbol_rate_sps", "max_symbol_rate_sps")}
        modem = modem_from_dict(data)
        assert modem.manufacturer == ""
        assert modem.min_symbol_rate_sps is None

    def test_missing_field_reports_which(self):
        with pytest.raises(ValueError, match="name"):
            modem_from_dict({k: v for k, v in VALID.items() if k != "name"})

    def test_missing_modcod_field(self):
        bad = {**VALID, "modcods": [{"modulation": "QPSK", "fec_rate": "3/4"}]}
        with pytest.raises(ValueError, match="spectral_efficiency"):
            modem_from_dict(bad)

    def test_rejects_non_positive_efficiency(self):
        bad = {**VALID, "modcods": [{**VALID["modcods"][0], "spectral_efficiency": 0}]}
        with pytest.raises(ValueError, match="spectral_efficiency"):
            modem_from_dict(bad)


class TestImportFile:
    def test_import_is_idempotent(self, tmp_path, db_session):
        path = tmp_path / "modem.json"
        path.write_text(json.dumps(VALID), encoding="utf-8")
        repo = SqlAlchemyModemRepository(db_session)
        import_modem_file(path, repo)
        import_modem_file(path, repo)
        assert len(repo.list_modems()) == 1
