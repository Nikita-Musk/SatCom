"""
Import modems from JSON files (data/modems/*.json — private data, not in git).

File format:
    {
      "name": "UHP-200",
      "manufacturer": "UHP Networks",
      "source": "UHP-200 datasheet rev. X, table 3",
      "min_symbol_rate_sps": 100000,
      "max_symbol_rate_sps": 45000000,
      "max_symbol_rate_sps_by_modulation": {"32APSK": 36000000},
      "modcods": [
        {"modulation": "QPSK", "fec_rate": "3/4",
         "spectral_efficiency": 1.487473, "required_es_n0_db": 4.03}
      ]
    }

Usage:  python -m app.infrastructure.modem_import data/modems/uhp-200.json [...]
"""
import json
import sys
from pathlib import Path

from sqlalchemy.orm import Session

from app.domain.modem import Modem, ModemRepository
from app.domain.waveform import ModCod


def modem_from_dict(data: dict[str, object]) -> Modem:
    """Build a Modem from parsed JSON. Raises ValueError with a readable message on bad data."""
    try:
        modcods = tuple(
            ModCod(
                modulation=str(item["modulation"]),
                fec_rate=str(item["fec_rate"]),
                spectral_efficiency=float(item["spectral_efficiency"]),
                ideal_es_n0_db=float(item["required_es_n0_db"]),
            )
            for item in data["modcods"]  # type: ignore[attr-defined]
        )
        min_rate = data.get("min_symbol_rate_sps")
        max_rate = data.get("max_symbol_rate_sps")
        modem = Modem(
            name=str(data["name"]),
            manufacturer=str(data.get("manufacturer", "")),
            source=str(data.get("source", "")),
            min_symbol_rate_sps=None if min_rate is None else float(min_rate),  # type: ignore[arg-type]
            max_symbol_rate_sps=None if max_rate is None else float(max_rate),  # type: ignore[arg-type]
            max_symbol_rate_by_modulation={
                str(k): float(v) for k, v in dict(data.get("max_symbol_rate_sps_by_modulation") or {}).items()  # type: ignore[call-overload]
            },
            modcods=modcods,
        )
    except KeyError as exc:
        raise ValueError(f"Missing field in modem file: {exc}") from exc
    for modcod in modem.modcods:
        if modcod.spectral_efficiency <= 0:
            raise ValueError(f"{modcod.modulation} {modcod.fec_rate}: spectral_efficiency must be > 0")
    return modem


def import_modem_file(path: Path, repository: ModemRepository) -> Modem:
    return repository.save(modem_from_dict(json.loads(path.read_text(encoding="utf-8"))))


def main(argv: list[str]) -> int:
    from app.infrastructure.db.repository import SqlAlchemyModemRepository
    from app.infrastructure.db.session import get_engine

    if not argv:
        print(__doc__)
        return 1
    with Session(get_engine()) as session:
        repository = SqlAlchemyModemRepository(session)
        for name in argv:
            modem = import_modem_file(Path(name), repository)
            print(f"Imported {modem.name}: {len(modem.modcods)} ModCods")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
