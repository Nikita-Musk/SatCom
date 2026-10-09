from functools import lru_cache

from app.application.calculate_link_budget import CalculateLinkBudget
from app.domain.propagation import SimplifiedItuModel
from app.domain.waveform import Dvbs2Catalog, ModCodCatalog


@lru_cache
def get_catalog() -> ModCodCatalog:
    return Dvbs2Catalog()


def get_use_case() -> CalculateLinkBudget:
    return CalculateLinkBudget(propagation_model=SimplifiedItuModel(), catalog=get_catalog())
