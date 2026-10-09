import os
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def get_database_url() -> str:
    """
    Database URL, resolved lazily from the environment:
    1. DATABASE_URL, if set;
    2. PostgreSQL built from POSTGRES_USER/PASSWORD/HOST/PORT/DB, if all are set;
    3. a local SQLite file in data/ (convenient for development without Docker).
    """
    if url := os.environ.get("DATABASE_URL"):
        return url
    keys = ("POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB")
    if all(os.environ.get(key) for key in keys):
        user, password, host, port, db = (os.environ[key] for key in keys)
        return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{db}"
    data_dir = _PROJECT_ROOT / "data"
    data_dir.mkdir(exist_ok=True)
    return f"sqlite:///{data_dir / 'satcom.db'}"
