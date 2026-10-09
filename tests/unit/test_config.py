from app.config import get_database_url

POSTGRES_ENV = {
    "POSTGRES_USER": "u",
    "POSTGRES_PASSWORD": "p",
    "POSTGRES_HOST": "db",
    "POSTGRES_PORT": "5432",
    "POSTGRES_DB": "satcom",
}


def test_database_url_has_priority(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///custom.db")
    for key, value in POSTGRES_ENV.items():
        monkeypatch.setenv(key, value)
    assert get_database_url() == "sqlite:///custom.db"


def test_postgres_url_from_parts(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for key, value in POSTGRES_ENV.items():
        monkeypatch.setenv(key, value)
    assert get_database_url() == "postgresql+psycopg://u:p@db:5432/satcom"


def test_sqlite_fallback(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for key in POSTGRES_ENV:
        monkeypatch.delenv(key, raising=False)
    assert get_database_url().startswith("sqlite:///")
