from dataclasses import replace

from app.domain.waveform import ModCod
from app.infrastructure.db.repository import SqlAlchemyModemRepository


class TestSqlAlchemyModemRepository:
    def test_save_and_load(self, db_session, synthetic_modem):
        repo = SqlAlchemyModemRepository(db_session)
        saved = repo.save(synthetic_modem)
        assert saved.id is not None

        loaded = repo.get(saved.id)
        assert loaded is not None
        assert loaded.name == "Test Modem"
        assert loaded.manufacturer == "Acme"
        assert loaded.source == "synthetic test data"
        assert loaded.min_symbol_rate_sps == 1e6
        assert loaded.get("8PSK", "2/3").ideal_es_n0_db == 9.0
        assert loaded.get("QPSK", "3/4").spectral_efficiency == 1.45

    def test_get_missing_returns_none(self, db_session):
        repo = SqlAlchemyModemRepository(db_session)
        assert repo.get(999) is None
        assert repo.get_by_name("nope") is None

    def test_get_by_name(self, db_session, synthetic_modem):
        repo = SqlAlchemyModemRepository(db_session)
        repo.save(synthetic_modem)
        assert repo.get_by_name("Test Modem") is not None

    def test_save_same_name_replaces_modcods_without_duplicating(self, db_session, synthetic_modem):
        repo = SqlAlchemyModemRepository(db_session)
        first = repo.save(synthetic_modem)
        updated = repo.save(replace(synthetic_modem, modcods=(ModCod("QPSK", "1/2", 0.99, 2.0),)))
        assert updated.id == first.id
        assert len(repo.list_modems()) == 1
        assert [(m.modulation, m.fec_rate) for m in updated.modcods] == [("QPSK", "1/2")]

    def test_list_sorted_by_name(self, db_session, synthetic_modem):
        repo = SqlAlchemyModemRepository(db_session)
        repo.save(replace(synthetic_modem, name="B modem"))
        repo.save(replace(synthetic_modem, name="A modem"))
        assert [m.name for m in repo.list_modems()] == ["A modem", "B modem"]
