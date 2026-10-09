from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.modem import Modem
from app.domain.waveform import ModCod
from app.infrastructure.db.models import ModemModCodRow, ModemRow


def _to_domain(row: ModemRow) -> Modem:
    return Modem(
        id=row.id,
        name=row.name,
        manufacturer=row.manufacturer,
        source=row.source,
        min_symbol_rate_sps=row.min_symbol_rate_sps,
        max_symbol_rate_sps=row.max_symbol_rate_sps,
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
