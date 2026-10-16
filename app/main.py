from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.analysis import router as analysis_router
from app.api.v1.budget import router as budget_router
from app.api.v1.catalog import router as catalog_router
from app.api.v1.modcods import router as modcods_router
from app.api.v1.modems import router as modems_router
from app.api.v1.network import router as network_router
from app.api.v1.satmaster import router as satmaster_router
from app.api.v1.scenarios import router as scenarios_router

app = FastAPI(title="SatCom API", version="0.1.0")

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
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/satellites")
def list_satellites() -> dict[str, list[object]]:
    return {"satellites": []}  # потом добавите данные
