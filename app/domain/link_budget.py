import math
from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.calculations.cn import calculate_cn, combine_cn_db
from app.domain.antenna import Antenna
from app.domain.earth_station import EarthStation, StationLosses
from app.domain.propagation import (
    LinkGeometry,
    PathLoss,
    PropagationConditions,
    PropagationModel,
)
from app.domain.satellite import Satellite
from app.domain.units import Frequency
from app.domain.waveform import Waveform
from app.validation.validators import validate_finite


@dataclass(frozen=True)
class LegResult:
    """Result of one direction of the link."""

    frequency: Frequency
    eirp_dbw: float
    g_over_t_db_k: float
    path_loss: PathLoss
    losses: StationLosses
    cn_db: float  # тепловой C/N участка (без помех)


@dataclass(frozen=True)
class Interference:
    """An extra noise-like contribution given as a carrier-to-interference ratio (dB)."""

    name: str
    c_over_i_db: float

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("Interference name must not be empty")
        validate_finite(c_over_i_db=self.c_over_i_db)


@dataclass(frozen=True)
class Contribution:
    """One term of the total noise: C/N (or C/I) in dB."""

    name: str
    cn_db: float


def sky_attenuation_db(path_loss: PathLoss) -> float:
    """Attenuation that also radiates noise: rain + clouds (gases are part of the clear-sky temperature)."""
    return path_loss.rain_db + path_loss.cloud_db


class LinkLeg(ABC):
    """One direction of a bent-pipe link (template method: subclasses supply EIRP and G/T)."""

    def __init__(self, station: EarthStation, satellite: Satellite, frequency: Frequency) -> None:
        self.station = station
        self.satellite = satellite
        self.frequency = frequency

    @property
    @abstractmethod
    def antenna(self) -> Antenna:
        """The earth-station antenna used on this leg."""

    @abstractmethod
    def eirp_dbw(self) -> float: ...

    @abstractmethod
    def g_over_t_db_k(self, path_loss: PathLoss) -> float:
        """Receiver figure of merit; may depend on the path (sky noise from rain)."""

    @abstractmethod
    def station_losses(self) -> StationLosses:
        """Pointing and polarization losses of the station antenna used on this leg."""

    def calculate(
        self,
        geometry: LinkGeometry,
        waveform: Waveform,
        conditions: PropagationConditions,
        model: PropagationModel,
    ) -> LegResult:
        path_loss = model.path_loss(
            self.frequency, geometry, self.station.location, conditions, self.antenna
        )
        eirp = self.eirp_dbw()
        g_over_t = self.g_over_t_db_k(path_loss)
        losses = self.station_losses()
        cn = calculate_cn(
            eirp_dbw=eirp,
            fspl_db=path_loss.total_db,
            g_over_t_db_k=g_over_t,
            bandwidth_hz=waveform.bandwidth.hz,
            additional_losses_db=losses.total_db,
        )
        return LegResult(self.frequency, eirp, g_over_t, path_loss, losses, cn)


class Uplink(LinkLeg):
    """Earth station → satellite."""

    @property
    def antenna(self) -> Antenna:
        return self.station.transmit.antenna

    def eirp_dbw(self) -> float:
        return self.station.transmit.eirp_dbw(self.frequency)

    def g_over_t_db_k(self, path_loss: PathLoss) -> float:
        return self.satellite.g_over_t_db_k

    def station_losses(self) -> StationLosses:
        return self.station.transmit.losses(self.frequency)


class Downlink(LinkLeg):
    """Satellite → earth station."""

    @property
    def antenna(self) -> Antenna:
        return self.station.receive.antenna

    def eirp_dbw(self) -> float:
        return self.satellite.eirp_dbw

    def g_over_t_db_k(self, path_loss: PathLoss) -> float:
        # Осадки и облака не только ослабляют сигнал, но и повышают шум неба
        return self.station.receive.g_over_t_db_k(
            self.frequency, sky_attenuation_db=sky_attenuation_db(path_loss)
        )

    def station_losses(self) -> StationLosses:
        return self.station.receive.losses(self.frequency)


@dataclass(frozen=True)
class LinkBudgetResult:
    geometry: LinkGeometry
    uplink: LegResult
    downlink: LegResult
    contributions: tuple[Contribution, ...]
    cn_db: float  # суммарный C/N со всеми помехами
    cn0_dbhz: float
    eb_n0_db: float
    required_eb_n0_db: float
    link_margin_db: float

    @property
    def is_viable(self) -> bool:
        return self.link_margin_db > 0


class LinkBudget:
    """Bent-pipe link budget: uplink + downlink combined into one carrier-to-noise ratio."""

    def __init__(
        self,
        uplink: Uplink,
        downlink: Downlink,
        waveform: Waveform,
        conditions: PropagationConditions,
        propagation_model: PropagationModel,
        geometry: LinkGeometry | None = None,
        interference: tuple[Interference, ...] = (),
    ) -> None:
        self.uplink = uplink
        self.downlink = downlink
        self.waveform = waveform
        self.conditions = conditions
        self.propagation_model = propagation_model
        self.interference = interference
        self.geometry = geometry or LinkGeometry.between(
            uplink.station.location, uplink.satellite
        )

    def calculate(self) -> LinkBudgetResult:
        self.geometry.ensure_usable()
        up = self.uplink.calculate(
            self.geometry, self.waveform, self.conditions, self.propagation_model
        )
        down = self.downlink.calculate(
            self.geometry, self.waveform, self.conditions, self.propagation_model
        )

        contributions = (
            Contribution("Uplink", up.cn_db),
            Contribution("Downlink", down.cn_db),
            *(Contribution(i.name, i.c_over_i_db) for i in self.interference),
        )
        cn = combine_cn_db(*(c.cn_db for c in contributions))
        cn0 = cn + 10 * math.log10(self.waveform.bandwidth.hz)
        eb_n0 = self.waveform.eb_n0_db(cn0)

        return LinkBudgetResult(
            geometry=self.geometry,
            uplink=up,
            downlink=down,
            contributions=contributions,
            cn_db=cn,
            cn0_dbhz=cn0,
            eb_n0_db=eb_n0,
            required_eb_n0_db=self.waveform.modcod.required_eb_n0_db,
            link_margin_db=self.waveform.link_margin_db(eb_n0),
        )
