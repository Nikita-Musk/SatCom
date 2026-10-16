from functools import lru_cache

from fastapi import Depends
from sqlalchemy.orm import Session

from app.application.budget_analysis import BudgetAnalysis
from app.application.budget_sensitivity import BudgetSensitivity
from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.application.calculate_network import CalculateNetwork
from app.domain.modem import ModemRepository
from app.domain.scenario import ScenarioRepository
from app.domain.carrier_budget import BudgetPropagation
from app.domain.propagation import ItuPropagationModel
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog, ModCodCatalog
from app.domain.catalog import PlaceCatalog, SatelliteCatalog
from app.infrastructure.db.catalog_repository import SqlAlchemyPlaceCatalog, SqlAlchemySatelliteCatalog
from app.infrastructure.db.repository import SqlAlchemyModemRepository, SqlAlchemyScenarioRepository
from app.infrastructure.db.session import get_session


@lru_cache
def get_catalog() -> ModCodCatalog:
    return Dvbs2Catalog()


@lru_cache
def get_extended_catalog() -> ModCodCatalog:
    return Dvbs2xCatalog()


def get_modem_repository(session: Session = Depends(get_session)) -> ModemRepository:
    return SqlAlchemyModemRepository(session)


def get_scenario_repository(session: Session = Depends(get_session)) -> ScenarioRepository:
    return SqlAlchemyScenarioRepository(session)


def _itu_model(rainfall_map_version: int) -> BudgetPropagation:
    return ItuPropagationModel(rainfall_map_version)


def get_carrier_budget_use_case(
    modems: ModemRepository = Depends(get_modem_repository),
) -> CalculateCarrierBudget:
    return CalculateCarrierBudget(_itu_model, get_catalog(), modems, get_extended_catalog())


def get_analysis(
    use_case: CalculateCarrierBudget = Depends(get_carrier_budget_use_case),
) -> BudgetAnalysis:
    return BudgetAnalysis(use_case)


def get_network(
    use_case: CalculateCarrierBudget = Depends(get_carrier_budget_use_case),
) -> CalculateNetwork:
    return CalculateNetwork(use_case)


def get_sensitivity(
    use_case: CalculateCarrierBudget = Depends(get_carrier_budget_use_case),
) -> BudgetSensitivity:
    return BudgetSensitivity(use_case)


def get_satellite_catalog(session: Session = Depends(get_session)) -> SatelliteCatalog:
    return SqlAlchemySatelliteCatalog(session)


def get_place_catalog(session: Session = Depends(get_session)) -> PlaceCatalog:
    return SqlAlchemyPlaceCatalog(session)
