from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.modem import Modem
from app.domain.scenario import Scenario, ScenarioNameTaken
from app.domain.waveform import ModCod
from app.infrastructure.db.models import ModemModCodRow, ModemRow, ScenarioRow


def _to_domain(row: ModemRow) -> Modem:
    return Modem(
        id=row.id,
        name=row.name,
        manufacturer=row.manufacturer,
        source=row.source,
        min_symbol_rate_sps=row.min_symbol_rate_sps,
        max_symbol_rate_sps=row.max_symbol_rate_sps,
        max_symbol_rate_by_modulation=dict(row.max_symbol_rate_by_modulation or {}),
        modcods=tuple(
            ModCod(m.modulation, m.fec_rate, m.spectral_efficiency, m.required_es_n0_db)
            for m in row.modcods
        ),
    )


class SqlAlchemyModemRepository:
    """ModemRepository backed by a SQLAlchemy session (PostgreSQL in production)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_modems(self) -> list[Modem]:
        rows = self._session.scalars(select(ModemRow).order_by(ModemRow.name)).all()
        return [_to_domain(row) for row in rows]

    def get(self, modem_id: int) -> Modem | None:
        row = self._session.get(ModemRow, modem_id)
        return _to_domain(row) if row else None

    def get_by_name(self, name: str) -> Modem | None:
        row = self._session.scalars(select(ModemRow).where(ModemRow.name == name)).first()
        return _to_domain(row) if row else None

    def save(self, modem: Modem) -> Modem:
        row = self._session.scalars(select(ModemRow).where(ModemRow.name == modem.name)).first()
        if row is None:
            row = ModemRow(name=modem.name)
            self._session.add(row)
        row.manufacturer = modem.manufacturer
        row.source = modem.source
        row.min_symbol_rate_sps = modem.min_symbol_rate_sps
        row.max_symbol_rate_sps = modem.max_symbol_rate_sps
        row.max_symbol_rate_by_modulation = dict(modem.max_symbol_rate_by_modulation) or None
        # Старые строки удаляем (flush) до вставки новых, иначе уникальный индекс
        # (modem_id, modulation, fec_rate) сработает на повторном сохранении.
        row.modcods.clear()
        self._session.flush()
        row.modcods = [
            ModemModCodRow(
                modulation=m.modulation,
                fec_rate=m.fec_rate,
                spectral_efficiency=m.spectral_efficiency,
                required_es_n0_db=m.ideal_es_n0_db,
            )
            for m in modem.modcods
        ]
        self._session.commit()
        return _to_domain(row)


def _aware(moment: datetime) -> datetime:
    """SQLite returns naive datetimes; everything is stored in UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _scenario_to_domain(row: ScenarioRow) -> Scenario:
    return Scenario(
        id=row.id,
        name=row.name,
        description=row.description,
        payload=row.payload,
        created_at=_aware(row.created_at),
        updated_at=_aware(row.updated_at),
    )


class SqlAlchemyScenarioRepository:
    """ScenarioRepository backed by a SQLAlchemy session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_scenarios(self) -> list[Scenario]:
        rows = self._session.scalars(select(ScenarioRow).order_by(ScenarioRow.updated_at.desc())).all()
        return [_scenario_to_domain(row) for row in rows]

    def get(self, scenario_id: int) -> Scenario | None:
        row = self._session.get(ScenarioRow, scenario_id)
        return _scenario_to_domain(row) if row else None

    def add(self, scenario: Scenario) -> Scenario:
        now = datetime.now(UTC)
        row = ScenarioRow(
            name=scenario.name,
            description=scenario.description,
            payload=scenario.payload,
            created_at=now,
            updated_at=now,
        )
        self._session.add(row)
        self._commit_or_name_taken(scenario.name)
        return _scenario_to_domain(row)

    def update(self, scenario_id: int, scenario: Scenario) -> Scenario | None:
        row = self._session.get(ScenarioRow, scenario_id)
        if row is None:
            return None
        row.name = scenario.name
        row.description = scenario.description
        row.payload = scenario.payload
        row.updated_at = datetime.now(UTC)
        self._commit_or_name_taken(scenario.name)
        return _scenario_to_domain(row)

    def delete(self, scenario_id: int) -> bool:
        row = self._session.get(ScenarioRow, scenario_id)
        if row is None:
            return False
        self._session.delete(row)
        self._session.commit()
        return True

    def _commit_or_name_taken(self, name: str) -> None:
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            raise ScenarioNameTaken(f"A scenario named '{name}' already exists") from exc
