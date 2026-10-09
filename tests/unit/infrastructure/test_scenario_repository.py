import time

import pytest

from app.domain.scenario import Scenario, ScenarioNameTaken
from app.infrastructure.db.repository import SqlAlchemyScenarioRepository

PAYLOAD = {"transmit_side": {"tx_power_w": 100}, "interference": [{"name": "ASI", "c_over_i_db": 25.5}]}


@pytest.fixture
def repo(db_session):
    return SqlAlchemyScenarioRepository(db_session)


class TestScenarioRepository:
    def test_add_and_get_roundtrip_keeps_payload_exactly(self, repo):
        saved = repo.add(Scenario("Москва Ku", PAYLOAD, "тест"))
        assert saved.id is not None
        loaded = repo.get(saved.id)
        assert loaded is not None
        assert loaded.name == "Москва Ku"
        assert loaded.description == "тест"
        assert loaded.payload == PAYLOAD

    def test_timestamps_are_timezone_aware(self, repo):
        saved = repo.add(Scenario("A", PAYLOAD))
        loaded = repo.get(saved.id)
        assert loaded.created_at.tzinfo is not None
        assert loaded.updated_at.tzinfo is not None

    def test_get_missing(self, repo):
        assert repo.get(999) is None

    def test_duplicate_name_rejected_and_session_stays_usable(self, repo):
        repo.add(Scenario("A", PAYLOAD))
        with pytest.raises(ScenarioNameTaken):
            repo.add(Scenario("A", PAYLOAD))
        assert len(repo.list_scenarios()) == 1
        repo.add(Scenario("B", PAYLOAD))
        assert len(repo.list_scenarios()) == 2

    def test_update_replaces_content_and_bumps_updated_at(self, repo):
        saved = repo.add(Scenario("A", PAYLOAD))
        time.sleep(0.01)
        updated = repo.update(saved.id, Scenario("A2", {"x": 1}, "новое"))
        assert updated.name == "A2" and updated.payload == {"x": 1} and updated.description == "новое"
        assert updated.created_at == saved.created_at
        assert updated.updated_at > saved.updated_at

    def test_update_missing(self, repo):
        assert repo.update(999, Scenario("A", PAYLOAD)) is None

    def test_update_to_a_taken_name_is_rejected(self, repo):
        repo.add(Scenario("A", PAYLOAD))
        b = repo.add(Scenario("B", PAYLOAD))
        with pytest.raises(ScenarioNameTaken):
            repo.update(b.id, Scenario("A", PAYLOAD))
        assert repo.get(b.id).name == "B"

    def test_update_keeping_own_name_is_fine(self, repo):
        a = repo.add(Scenario("A", PAYLOAD))
        assert repo.update(a.id, Scenario("A", {"y": 2})).payload == {"y": 2}

    def test_delete(self, repo):
        saved = repo.add(Scenario("A", PAYLOAD))
        assert repo.delete(saved.id) is True
        assert repo.get(saved.id) is None
        assert repo.delete(saved.id) is False

    def test_list_most_recently_changed_first(self, repo):
        first = repo.add(Scenario("first", PAYLOAD))
        time.sleep(0.01)
        repo.add(Scenario("second", PAYLOAD))
        time.sleep(0.01)
        repo.update(first.id, Scenario("first", PAYLOAD))
        assert [s.name for s in repo.list_scenarios()] == ["first", "second"]

    def test_empty_name_rejected(self):
        with pytest.raises(ValueError):
            Scenario("  ", PAYLOAD)
