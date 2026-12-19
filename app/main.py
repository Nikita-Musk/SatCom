import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.v1.analysis import router as analysis_router
from app.api.v1.budget import router as budget_router
from app.api.v1.catalog import router as catalog_router
from app.api.v1.modcods import router as modcods_router
from app.api.v1.modems import router as modems_router
from app.api.v1.network import router as network_router
from app.api.v1.satmaster import router as satmaster_router
from app.api.v1.scenarios import router as scenarios_router
from app.infrastructure.db.session import get_engine
from app.logging_config import configure_logging
from app.version import __version__

logger = logging.getLogger(__name__)

configure_logging()

app = FastAPI(title="SatCom API", version=__version__)

# Dev-сервер фронтенда (Vite)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(modcods_router, prefix="/api/v1")
app.include_router(analysis_router, prefix="/api/v1")
app.include_router(budget_router, prefix="/api/v1")
app.include_router(catalog_router, prefix="/api/v1")
app.include_router(modems_router, prefix="/api/v1")
app.include_router(network_router, prefix="/api/v1")
app.include_router(satmaster_router, prefix="/api/v1")
app.include_router(scenarios_router, prefix="/api/v1")


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "SatCom API is running successfully!"}


@app.get("/health")
def health() -> dict[str, object]:
    """Liveness/readiness: версия приложения и доступность БД."""
    db_ok = True
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db_ok = False
        logger.exception("Health check: database is unreachable")
    return {
        "status": "ok" if db_ok else "degraded",
        "version": __version__,
        "database": "ok" if db_ok else "unavailable",
    }


@app.get("/satellites")
def list_satellites() -> dict[str, list[object]]:
    return {"satellites": []}  # потом добавите данные
