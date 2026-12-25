"""
Helpers for the validation against link budgets published by other parties (ETSI, DVB, operators).

A published budget prints its own attenuations; to check only the arithmetic of the budget (not the propagation model) they are
fed into the program through a propagation model that returns them as they are. Public data only: nothing here comes from
SatMaster reports.
"""
import math

from app.application.calculate_carrier_budget import CalculateCarrierBudget
from app.domain.propagation import PathLoss
from app.domain.waveform import Dvbs2Catalog, Dvbs2xCatalog
from app.schemas.budget import BudgetRequest, BudgetResponse, CaseResultDto


def attenuation(gas: float, rain: float = 0.0, cloud: float = 0.0, scintillation: float = 0.0) -> PathLoss:
    """The printed attenuations of one path; the total is the one of ITU-R P.618 §2.5 (gases + root of the rest)."""
    total = gas + math.sqrt((rain + cloud) ** 2 + scintillation**2)
    return PathLoss(fspl_db=0.0, gaseous_db=gas, rain_db=rain, atmospheric_total_db=total, cloud_db=cloud, scintillation_db=scintillation)


class PrintedWeather:
    """A propagation model with the attenuations of a published budget: clear sky and the faded path of each leg."""

    def __init__(
        self,
        uplink_ghz: float,
        uplink: tuple[PathLoss, PathLoss],
        downlink: tuple[PathLoss, PathLoss],
        surface_temperature_k: float = 288.0,
        rain_xpd_db: float = 40.0,
    ) -> None:
        self._uplink_ghz = uplink_ghz
        self._clear = {True: uplink[0], False: downlink[0]}
        self._faded = {True: uplink[1], False: downlink[1]}
        self._surface_k = surface_temperature_k
        self._xpd = rain_xpd_db

    def _is_uplink(self, frequency) -> bool:
        return abs(frequency.ghz - self._uplink_ghz) < 1e-9

    def path_loss(self, frequency, geometry, site, conditions, antenna) -> PathLoss:
        return self._faded[self._is_uplink(frequency)]

    def clear_sky_loss(self, frequency, geometry, site, conditions, antenna) -> PathLoss:
        return self._clear[self._is_uplink(frequency)]

    def topographic_altitude_m(self, latitude_deg: float, longitude_deg: float) -> float:
        return 0.0

    def surface_temperature_k(self, site) -> float:
        return self._surface_k

    def rain_cross_polar_discrimination_db(self, frequency, geometry, conditions, rain_attenuation_db: float) -> float:
        return self._xpd


def run_budget(request: BudgetRequest, weather) -> BudgetResponse:
    """The whole budget of the program with the given propagation model."""
    return CalculateCarrierBudget(lambda _version: weather, Dvbs2Catalog(), extended_catalog=Dvbs2xCatalog()).execute(request)


def case(response: BudgetResponse, name: str) -> CaseResultDto:
    return next(c for c in response.cases if c.name == name)


def combine_db(*c_over_x_db: float) -> float:
    """Several C/N or C/I values (dB) added as noise powers."""
    return -10.0 * math.log10(sum(10.0 ** (-value / 10.0) for value in c_over_x_db))
