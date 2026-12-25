"""
End-to-end carrier budget through a transponder — the "SatMaster-style" link budget.

A carrier is sent from one earth station to the satellite and received by another. The result is
calculated for three situations: clear sky, rain on the uplink only and rain on the downlink only.
Formulas and their numerical verification: .kimi/reference/satmaster_report_analysis.md
"""
import math
from dataclasses import dataclass, replace
from typing import Protocol

from app.calculations.antenna import calculate_antenna_gain
from app.calculations.cn import combine_cn_db
from app.calculations.cnc import cnc_degradation_db, cnc_support_reasons
from app.calculations.constants import (
    COSMIC_BACKGROUND_K,
    DEFAULT_LNB_NOISE_FIGURE_DB,
    LIGHT_SPEED_KM_S,
    MEAN_RADIATING_TEMPERATURE_K,
    REFERENCE_TEMPERATURE_K,
)
from app.calculations.fspl import calculate_fspl
from app.calculations.multi_carrier import c_over_im_at_ibo_db
from app.calculations.transmitter import calculate_ibo_from_obo, calculate_obo_from_ibo
from app.calculations.noise import (
    calculate_clear_sky_antenna_noise,
    calculate_ground_noise_k,
    calculate_rain_mean_radiating_temperature_k,
)
from app.calculations.transponder import (
    HOURS_PER_MONTH,
    HOURS_PER_YEAR,
    effective_sfd_dbw_m2,
    gain_1m2_db,
    interference_c_over_i_db,
    link_downtime_hours,
    noise_bandwidth_dbhz,
    split_unavailability,
    thermal_c_over_no_dbhz,
    uplink_eirp_for_saturation_dbw,
    worst_month_unavailability_pct,
)
from app.domain.antenna import Antenna
from app.domain.backoff import BackOff, BackoffSource, resolve_backoff
from app.domain.earth_station import GroundLocation
from app.domain.propagation import LinkGeometry, PathLoss, PropagationConditions, PropagationModel
from app.domain.satellite import Satellite
from app.domain.units import Frequency
from app.domain.waveform import ModCod
from app.validation.validators import (
    validate_finite,
    validate_non_negative,
    validate_positive_finite,
    validate_range,
)

CASES = ("Clear", "Rain Up", "Rain Dn")


class BudgetPropagation(PropagationModel, Protocol):
    """A propagation model that can also describe the clear sky and the site temperature."""

    def clear_sky_loss(
        self,
        frequency: Frequency,
        geometry: LinkGeometry,
        site: GroundLocation,
        conditions: PropagationConditions,
        antenna: Antenna,
    ) -> PathLoss: ...

    def surface_temperature_k(self, site: GroundLocation) -> float: ...

    def topographic_altitude_m(self, latitude_deg: float, longitude_deg: float) -> float: ...


_UNSET = object()  # ещё не вычислено

# Допуск на «ровно 100 %»: сбалансированная точка даёт долю мощности 100 % с точностью до округления
FIT_TOLERANCE_PCT = 0.01

# Диапазон поиска мощности uplink (EIRP несущей, дБВт) и допуск, с которым «дальше мощность уже не помогает»
SIZING_EIRP_FLOOR_DBW = 20.0
SIZING_EIRP_CEILING_DBW = 120.0
UNREACHABLE_TOLERANCE_DB = 0.05

# --- inputs ------------------------------------------------------------------------------


@dataclass(frozen=True)
class InterferenceDensities:
    """Interference densities at saturation (Csat/Io, dB·Hz): adjacent channel, adjacent satellite, co-channel."""

    adjacent_channel_dbhz: float
    adjacent_satellite_dbhz: float
    co_channel_dbhz: float

    def __post_init__(self) -> None:
        for name, value in (
            ("adjacent_channel_dbhz", self.adjacent_channel_dbhz),
            ("adjacent_satellite_dbhz", self.adjacent_satellite_dbhz),
            ("co_channel_dbhz", self.co_channel_dbhz),
        ):
            if math.isnan(value) or value == -math.inf:
                raise ValueError(f"Parameter '{name}' must be a number or +inf (no interference), got {value}")

    @classmethod
    def none(cls) -> "InterferenceDensities":
        """No interference is accounted for (the densities are not known)."""
        return cls(math.inf, math.inf, math.inf)

    @property
    def is_none(self) -> bool:
        return all(math.isinf(v) for v in (self.adjacent_channel_dbhz, self.adjacent_satellite_dbhz, self.co_channel_dbhz))


@dataclass(frozen=True)
class FrequencyReuse:
    """
    The wanted satellite reuses the frequencies on the opposite polarization with a carrier of the
    same level and bandwidth. The cross-polar interference of a leg is then its total cross-polar
    discrimination:  1/XPD = 1/XPD_station + 1/XPD_satellite + 1/XPD_rain  (rain per ITU-R P.618).
    """

    station_xpd_db: float
    satellite_xpd_db: float

    def __post_init__(self) -> None:
        validate_finite(station_xpd_db=self.station_xpd_db, satellite_xpd_db=self.satellite_xpd_db)


@dataclass(frozen=True)
class StationSite:
    """One earth station seen from one leg: place, frequency, antenna and its losses."""

    location: GroundLocation
    frequency: Frequency
    antenna: Antenna
    polarization_tilt_deg: float = 45.0  # наклон относительно горизонтали по ITU-R P.838
    antenna_gain_dbi: float | None = None  # задан → вместо расчёта по КПД
    coupling_loss_db: float = 0.0
    mispoint_loss_db: float = 0.0
    other_losses_db: float = 0.0  # прочие потери (выигрыш от разнесения — отрицательный)

    def __post_init__(self) -> None:
        validate_non_negative(coupling_loss_db=self.coupling_loss_db, mispoint_loss_db=self.mispoint_loss_db)
        validate_finite(other_losses_db=self.other_losses_db)
        validate_range(self.polarization_tilt_deg, 0.0, 90.0, "polarization_tilt_deg")

    @property
    def gain_dbi(self) -> float:
        if self.antenna_gain_dbi is not None:
            return self.antenna_gain_dbi
        return calculate_antenna_gain(
            self.antenna.diameter.meters, self.frequency.ghz, self.antenna.efficiency
        )

    @property
    def efficiency(self) -> float:
        """Antenna efficiency; with a typed gain it is what that gain implies for the aperture."""
        if self.antenna_gain_dbi is None:
            return self.antenna.efficiency
        ideal_dbi = calculate_antenna_gain(self.antenna.diameter.meters, self.frequency.ghz, 1.0)
        return 10 ** ((self.antenna_gain_dbi - ideal_dbi) / 10)


@dataclass(frozen=True)
class UplinkSpec:
    site: StationSite
    interference: InterferenceDensities
    hpa_c_over_imo_dbhz: float  # C/IMo усилителя станции
    hpa_output_backoff_db: float | None = None  # None → по ModCod и типу усилителя
    power_control_db: float = 0.0  # сколько дБ мощности станция может добавить в дождь
    carriers_per_hpa: int = 1
    hpa_type: str = "TWTA"  # характеристика усилителя для автоматического back-off
    hpa_backoff_is_typical: bool = False  # output back-off не задан пользователем, а выбран автоматически (методика)

    def __post_init__(self) -> None:
        validate_non_negative(power_control_db=self.power_control_db)
        if self.hpa_output_backoff_db is not None:
            validate_non_negative(hpa_output_backoff_db=self.hpa_output_backoff_db)
        if math.isnan(self.hpa_c_over_imo_dbhz) or self.hpa_c_over_imo_dbhz == -math.inf:
            raise ValueError("hpa_c_over_imo_dbhz must be a number or +inf (no intermodulation)")
        if self.carriers_per_hpa < 1:
            raise ValueError("carriers_per_hpa must be at least 1")


@dataclass(frozen=True)
class DownlinkSpec:
    site: StationSite
    interference: InterferenceDensities
    antenna_noise_temperature_k: float | None  # None → расчёт: небо по газам ITU-R + земля и перелив 90·(1 − КПД)
    lnb_noise_figure_db: float | None = None
    lnb_temperature_k: float | None = None
    reference_temperature_k: float = REFERENCE_TEMPERATURE_K  # T0 для шума фидера и LNB
    mean_radiating_temperature_k: float | None = None  # None → по приземной температуре ITU-R P.1510 (калибровка SatMaster)

    def __post_init__(self) -> None:
        validate_positive_finite(reference_temperature_k=self.reference_temperature_k)
        if self.antenna_noise_temperature_k is not None:
            validate_positive_finite(antenna_noise_temperature_k=self.antenna_noise_temperature_k)
        if self.mean_radiating_temperature_k is not None:
            validate_positive_finite(mean_radiating_temperature_k=self.mean_radiating_temperature_k)
        if self.lnb_noise_figure_db is not None and self.lnb_temperature_k is not None:
            raise ValueError("Give either the LNB noise figure or the LNB noise temperature, not both")
        if self.lnb_noise_figure_db is not None:
            validate_non_negative(lnb_noise_figure_db=self.lnb_noise_figure_db)
        if self.lnb_temperature_k is not None:
            validate_non_negative(lnb_temperature_k=self.lnb_temperature_k)

    @property
    def lnb_temperature(self) -> float:
        if self.lnb_temperature_k is not None:
            return self.lnb_temperature_k
        noise_figure = DEFAULT_LNB_NOISE_FIGURE_DB if self.lnb_noise_figure_db is None else self.lnb_noise_figure_db
        return self.reference_temperature_k * (10 ** (noise_figure / 10) - 1)

    @property
    def lnb_is_automatic(self) -> bool:
        return self.lnb_noise_figure_db is None and self.lnb_temperature_k is None


@dataclass(frozen=True)
class TransponderSpec:
    sfd_reference_dbw_m2: float
    g_over_t_reference_db_k: float
    g_over_t_uplink_db_k: float  # G/T спутника в направлении станции uplink
    eirp_saturation_dbw: float  # EIRP насыщения в направлении станции downlink
    bandwidth: Frequency
    obo_total_db: float | None = None  # None → по ModCod и кривой усилителя
    c_over_im_db: float | None = None  # None → интермодуляции нет (одна несущая)
    ibo_total_db: float | None = None  # None → по кривой усилителя из OBO
    attenuator_pad_db: float = 0.0
    kind: str = "TWTA"
    # Несущая делит транспондер с другими: рабочая точка подбирается так, чтобы доля мощности несущей равнялась
    # доле её полосы (balanced link). Значение — доля полосы (0…1). IBO/OBO в этом режиме не задаются.
    balanced_bandwidth_share: float | None = None
    # В режиме balanced C/IM, если не задан, берётся по OBO: типовая точка и закон третьего порядка (+2 дБ на дБ)
    c_over_im_follows_back_off: bool = False
    # Диапазон, по которому берётся закон C/IM (у SatMaster в Ku он выше, чем в C); None — закон C-диапазона
    c_over_im_band: str | None = None
    # C/IM транспондера в дожде на uplink: False — постоянный, как у SatMaster (так верно, когда все несущие замирают вместе);
    # True — падает вместе с несущей (остальные несущие не замирают, шум интермодуляции прежний), как в примере ETSI TR 102 376-1
    c_over_im_falls_with_fade: bool = False
    backoff_is_typical: bool = False  # IBO/OBO выбраны автоматически (типовая точка), а не заданы пользователем
    # В режиме balanced: не заходить ближе к насыщению, чем рабочая точка для ModCod
    balanced_floor_at_modcod: bool = False
    # В режиме balanced: не ближе к насыщению, чем это OBO (IBO по кривой усилителя для числа несущих). Так задаётся нижняя
    # граница общего транспондера — фиксированная точка методики (OBO 3 дБ): точка ModCod из замеров EBU относится к одной
    # несущей, а у нескольких несущих нелинейность уже учтена законом C/IM, и ближе к насыщению он только ухудшает бюджет
    balanced_floor_obo_db: float | None = None
    # В режиме balanced: не глубже этого OBO (типовая точка транспондера): если линии нужно меньше мощности, остаток
    # остаётся у транспондера (PEB меньше полосы), а не уводит его в глубокий back-off
    balanced_obo_ceiling_db: float | None = None
    # Сколько несущих в транспондере: от этого зависит связь IBO ↔ OBO (классы: одна, две, три и больше)
    carrier_count: int = 4

    def __post_init__(self) -> None:
        validate_finite(
            sfd_reference_dbw_m2=self.sfd_reference_dbw_m2,
            g_over_t_reference_db_k=self.g_over_t_reference_db_k,
            g_over_t_uplink_db_k=self.g_over_t_uplink_db_k,
            eirp_saturation_dbw=self.eirp_saturation_dbw,
        )
        validate_non_negative(attenuator_pad_db=self.attenuator_pad_db)
        if self.balanced_bandwidth_share is not None:
            validate_range(self.balanced_bandwidth_share, 1e-6, 1.0, "balanced_bandwidth_share")
            if self.ibo_total_db is not None or self.obo_total_db is not None:
                raise ValueError("The balanced operating point is chosen by the budget: do not give the transponder back-off")
        if self.c_over_im_db is not None:
            validate_finite(c_over_im_db=self.c_over_im_db)

    @property
    def effective_sfd_dbw_m2(self) -> float:
        return effective_sfd_dbw_m2(
            self.sfd_reference_dbw_m2,
            self.g_over_t_uplink_db_k,
            self.g_over_t_reference_db_k,
            self.attenuator_pad_db,
        )


@dataclass(frozen=True)
class CarrierInCarrierSpec:
    """
    Carrier-in-carrier (DoubleTalk, CDM-760): the carrier returns through a non-processing satellite
    (loop-back) and interferes with the wanted carrier at the same demodulator. The modem cancels it
    with a residual degradation Δ(r) added to the required Es/N0 (not an extra C/I term).
    """

    other_downlink_eirp_dbw: float | None = None  # EIRP чужой несущей на выходе транспондера; None → равна своей (r = 0)
    other_symbol_rate_sps: float | None = None  # None → равна символьной скорости своей (отношение 1:1)
    loop_delay_ms: float | None = None  # None → задержка loop-back по геометрии бюджета (путь туда и обратно)

    def __post_init__(self) -> None:
        if self.other_downlink_eirp_dbw is not None:
            validate_finite(other_downlink_eirp_dbw=self.other_downlink_eirp_dbw)
        if self.other_symbol_rate_sps is not None:
            validate_positive_finite(other_symbol_rate_sps=self.other_symbol_rate_sps)
        if self.loop_delay_ms is not None:
            validate_finite(loop_delay_ms=self.loop_delay_ms)


@dataclass(frozen=True)
class CarrierSpec:
    modcod: ModCod
    information_rate_bps: float
    overhead_pct: float = 0.0
    roll_off: float = 0.20
    spacing_factor: float = 1.3
    allocation_step_hz: float = 10_000.0
    implementation_loss_db: float = 0.0
    system_margin_db: float = 0.0
    spreading_gain_db: float = 0.0
    carrier_in_carrier: CarrierInCarrierSpec | None = None

    def __post_init__(self) -> None:
        validate_positive_finite(
            information_rate_bps=self.information_rate_bps,
            spacing_factor=self.spacing_factor,
            allocation_step_hz=self.allocation_step_hz,
        )
        validate_non_negative(
            overhead_pct=self.overhead_pct,
            implementation_loss_db=self.implementation_loss_db,
            system_margin_db=self.system_margin_db,
            spreading_gain_db=self.spreading_gain_db,
        )
        validate_range(self.roll_off, 0.0, 1.0, "roll_off")

    @classmethod
    def from_symbol_rate(
        cls,
        modcod: ModCod,
        symbol_rate_sps: float,
        overhead_pct: float = 0.0,
        carrier_in_carrier: CarrierInCarrierSpec | None = None,
        **kwargs: float,
    ) -> "CarrierSpec":
        """A carrier given by its symbol rate: info·(1 + overhead) = Rs·η."""
        validate_positive_finite(symbol_rate_sps=symbol_rate_sps)
        information_rate = symbol_rate_sps * modcod.spectral_efficiency / (1 + overhead_pct / 100)
        return cls(modcod, information_rate, overhead_pct, carrier_in_carrier=carrier_in_carrier, **kwargs)

    @classmethod
    def from_occupied_bandwidth(
        cls,
        modcod: ModCod,
        occupied_bandwidth_hz: float,
        roll_off: float = 0.20,
        overhead_pct: float = 0.0,
        carrier_in_carrier: CarrierInCarrierSpec | None = None,
        **kwargs: float,
    ) -> "CarrierSpec":
        """A carrier given by the bandwidth it occupies: Rs = B/(1 + roll-off)."""
        validate_positive_finite(occupied_bandwidth_hz=occupied_bandwidth_hz)
        return cls.from_symbol_rate(
            modcod,
            occupied_bandwidth_hz / (1 + roll_off),
            overhead_pct,
            roll_off=roll_off,
            carrier_in_carrier=carrier_in_carrier,
            **kwargs,
        )

    @property
    def information_rate_with_overhead_bps(self) -> float:
        return self.information_rate_bps * (1 + self.overhead_pct / 100)

    @property
    def symbol_rate_sps(self) -> float:
        # transmit_rate = info/FEC_eff, symbol rate = transmit_rate/bits = info/η
        return self.information_rate_with_overhead_bps / self.modcod.spectral_efficiency

    @property
    def transmit_rate_bps(self) -> float:
        bits_per_symbol = round(self._bits_per_symbol())
        return self.symbol_rate_sps * bits_per_symbol

    @property
    def fec_rate_effective(self) -> float:
        return self.modcod.spectral_efficiency / self._bits_per_symbol()

    def _bits_per_symbol(self) -> float:
        orders = {"BPSK": 1, "QPSK": 2, "8PSK": 3, "8APSK": 3, "16APSK": 4, "32APSK": 5, "64APSK": 6, "128APSK": 7, "256APSK": 8}
        bits = orders.get(self.modcod.modulation)
        if bits is None:
            raise ValueError(f"Unknown bits per symbol for modulation '{self.modcod.modulation}'")
        return float(bits)

    @property
    def occupied_bandwidth_hz(self) -> float:
        return self.symbol_rate_sps * (1 + self.roll_off)

    @property
    def minimum_allocated_bandwidth_hz(self) -> float:
        return self.symbol_rate_sps * self.spacing_factor

    @property
    def allocated_bandwidth_hz(self) -> float:
        steps = math.ceil(self.minimum_allocated_bandwidth_hz / self.allocation_step_hz - 1e-9)
        return steps * self.allocation_step_hz

    @property
    def noise_bandwidth_dbhz(self) -> float:
        return noise_bandwidth_dbhz(self.symbol_rate_sps) - self.spreading_gain_db

    @property
    def required_es_n0_db(self) -> float:
        return self.modcod.ideal_es_n0_db


@dataclass(frozen=True)
class AvailabilityTarget:
    overall_pct: float
    uplink_pct: float | None = None  # None → подбирается (AUTO)

    def __post_init__(self) -> None:
        # Модель ITU-R надёжна для простоя участка 0.001…5 %: общая доступность 95…99.99 %
        validate_range(self.overall_pct, 95.0, 99.99, "overall_pct")
        if self.uplink_pct is not None:
            validate_range(self.uplink_pct, 95.0, 99.999, "uplink_pct")
            if self.uplink_pct < self.overall_pct:
                raise ValueError("Uplink availability cannot be below the overall availability")


# --- results -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Attenuation:
    gaseous_db: float
    scintillation_db: float
    cloud_db: float
    rain_db: float
    total_db: float

    @classmethod
    def clear(cls, gaseous_db: float) -> "Attenuation":
        return cls(gaseous_db, 0.0, 0.0, 0.0, gaseous_db)

    @classmethod
    def from_path_loss(cls, loss: PathLoss) -> "Attenuation":
        return cls(loss.gaseous_db, loss.scintillation_db, loss.cloud_db, loss.rain_db, loss.atmospheric_total_db)

    @property
    def precipitation_db(self) -> float:
        """Everything but the gases: rain, clouds and scintillation combined."""
        return self.total_db - self.gaseous_db

    @property
    def noise_producing_db(self) -> float:
        """What makes the sky noisy in rain: the absorption of rain and clouds (scintillation only fluctuates the signal)."""
        return self.rain_db + self.cloud_db


@dataclass(frozen=True)
class InterferenceBreakdown:
    adjacent_channel_db: float
    adjacent_satellite_db: float
    co_channel_db: float
    intermodulation_db: float
    cross_polar_db: float = math.inf  # повторное использование частот; inf — не используется

    @property
    def total_db(self) -> float:
        return combine_cn_db(
            self.adjacent_channel_db,
            self.adjacent_satellite_db,
            self.co_channel_db,
            self.intermodulation_db,
            self.cross_polar_db,
        )


@dataclass(frozen=True)
class UplinkCase:
    eirp_dbw: float
    power_control_used_db: float
    ibo_total_db: float
    ibo_per_carrier_db: float
    mispoint_db: float
    fspl_db: float
    attenuation: Attenuation
    other_losses_db: float
    c_over_no_dbhz: float
    c_over_n_db: float
    interference: InterferenceBreakdown
    c_over_ni_db: float
    eb_over_nio_db: float


@dataclass(frozen=True)
class DownlinkCase:
    eirp_saturation_dbw: float
    obo_total_db: float
    obo_per_carrier_db: float
    eirp_per_carrier_dbw: float
    mispoint_db: float
    fspl_db: float
    attenuation: Attenuation
    other_losses_db: float
    noise_increase_db: float
    degradation_db: float
    system_noise_k: float
    g_over_t_db_k: float
    c_over_no_dbhz: float
    c_over_n_db: float
    interference: InterferenceBreakdown
    c_over_ni_db: float
    eb_over_nio_db: float


@dataclass(frozen=True)
class EndToEndCase:
    c_over_no_dbhz: float
    c_over_n_db: float
    interference: InterferenceBreakdown
    c_over_i_db: float
    c_over_n0io_dbhz: float
    c_over_ni_db: float
    eb_over_nio_db: float
    implementation_loss_db: float
    system_margin_db: float
    net_es_over_nio_db: float
    required_es_over_nio_db: float
    excess_margin_db: float
    cnc_level_ratio_db: float | None = None  # r на входе демодулятора; None — CnC выключен
    cnc_degradation_db: float | None = None  # Δ(r), прибавленная к требуемому Es/N0; None — CnC выключен


@dataclass(frozen=True)
class EirpDensity:
    flange_transmit_dbw_hz: float
    satellite_dbw_hz: float
    flange_receive_dbw_hz: float


@dataclass(frozen=True)
class CaseResult:
    name: str
    uplink: UplinkCase
    downlink: DownlinkCase
    end_to_end: EndToEndCase
    eirp_density: EirpDensity


@dataclass(frozen=True)
class SaturationResult:
    gain_1m2_db: float
    uplink_c_over_no_dbhz: float
    downlink_c_over_no_dbhz: float
    total_c_over_no_dbhz: float
    uplink_eirp_for_saturation_dbw: float


@dataclass(frozen=True)
class LegGeneral:
    elevation_deg: float
    azimuth_deg: float
    distance_km: float
    delay_s: float
    antenna_efficiency_pct: float
    antenna_gain_dbi: float
    availability_pct: float
    downtime_hours: float
    worst_month_availability_pct: float
    worst_month_downtime_hours: float
    xpd_rain_db: float  # кросс-поляризационная развязка в дожде (ITU-R P.618); inf — дождя нет


@dataclass(frozen=True)
class StationPower:
    eirp_per_carrier_dbw: float
    power_control_db: float
    total_eirp_dbw: float
    antenna_gain_dbi: float
    flange_power_dbw: float
    hpa_output_backoff_db: float
    waveguide_loss_db: float
    carriers_per_hpa: int
    hpa_power_dbw: float

    @property
    def hpa_power_w(self) -> float:
        return 10 ** (self.hpa_power_dbw / 10)


@dataclass(frozen=True)
class SpaceSegment:
    overall_availability_pct: float
    information_rate_bps: float
    information_rate_with_overhead_bps: float
    transmit_rate_bps: float
    symbol_rate_sps: float
    noise_bandwidth_dbhz: float
    occupied_bandwidth_hz: float
    minimum_allocated_bandwidth_hz: float
    allocated_bandwidth_hz: float
    link_efficiency_bps_hz: float
    bandwidth_used_pct: float
    used_power_dbw: float
    power_used_pct: float
    max_carriers: float
    limited_by: str
    power_equivalent_bandwidth_hz: float

    @property
    def fits_bandwidth(self) -> bool:
        """The carrier is not wider than the transponder (no power can help against that)."""
        return self.bandwidth_used_pct <= 100.0 + FIT_TOLERANCE_PCT

    @property
    def fits_power(self) -> bool:
        """The carrier does not take more power than the transponder gives at its operating point."""
        return self.power_used_pct <= 100.0 + FIT_TOLERANCE_PCT

    @property
    def fits_transponder(self) -> bool:
        """The carrier needs no more bandwidth and no more power than the transponder has."""
        return self.fits_bandwidth and self.fits_power


@dataclass(frozen=True)
class BudgetResult:
    uplink_unavailability_pct: float
    downlink_unavailability_pct: float
    transponder_backoff: BackOff
    hpa_backoff: BackOff
    antenna_noise_k: float
    antenna_noise_is_automatic: bool
    lnb_is_automatic: bool
    saturation: SaturationResult
    uplink_general: LegGeneral
    downlink_general: LegGeneral
    cases: tuple[CaseResult, ...]
    station_power: StationPower
    space_segment: SpaceSegment
    # Sizing found no uplink power that reaches the required Es/No at this availability (the result shows the best effort)
    sizing_unreachable: bool = False
    # CnC включён, но параметры линии вне лимитов CDM-760 (пусто — CnC не задан или поддерживается)
    cnc_unsupported_reasons: tuple[str, ...] = ()

    def case(self, name: str) -> CaseResult:
        return next(c for c in self.cases if c.name == name)

    @property
    def cnc_supported(self) -> bool:
        return not self.cnc_unsupported_reasons

    @property
    def worst_excess_margin_db(self) -> float:
        """The smaller of the margins in the two rain situations."""
        return min(self.case("Rain Up").end_to_end.excess_margin_db, self.case("Rain Dn").end_to_end.excess_margin_db)

    @property
    def fits_transponder(self) -> bool:
        return self.space_segment.fits_transponder

    @property
    def bandwidth_margin_db(self) -> float:
        """The worst margin, or −inf when the carrier is wider than the transponder or CnC is unsupported."""
        return self.worst_excess_margin_db if self.space_segment.fits_bandwidth and self.cnc_supported else -math.inf

    @property
    def feasible_margin_db(self) -> float:
        """The worst margin, or −inf when the carrier does not fit into the transponder or CnC is unsupported."""
        return self.worst_excess_margin_db if self.fits_transponder and self.cnc_supported else -math.inf


# --- the budget ----------------------------------------------------------------------------

class CarrierBudget:
    """
    Link budget of one carrier through a transponder.

    The uplink EIRP is either given (`evaluate`) or sized so that the required Es/No is just met
    in both rain situations at the requested availability (`size_uplink_eirp`).
    """

    def __init__(
        self,
        uplink: UplinkSpec,
        downlink: DownlinkSpec,
        satellite_longitude_deg: float,
        transponder: TransponderSpec,
        carrier: CarrierSpec,
        availability: AvailabilityTarget,
        propagation: BudgetPropagation,
        frequency_reuse: FrequencyReuse | None = None,
    ) -> None:
        self.frequency_reuse = frequency_reuse
        self.uplink = uplink
        self.downlink = downlink
        self.transponder = transponder
        self.satellite_longitude_deg = satellite_longitude_deg
        self.carrier = carrier
        self.availability = availability
        self.propagation = propagation

        satellite = Satellite(
            longitude_deg=satellite_longitude_deg,
            eirp_dbw=transponder.eirp_saturation_dbw,
            g_over_t_db_k=transponder.g_over_t_uplink_db_k,
        )
        self.uplink_geometry = LinkGeometry.between(uplink.site.location, satellite)
        self.downlink_geometry = LinkGeometry.between(downlink.site.location, satellite)
        self.uplink_geometry.ensure_usable()
        self.downlink_geometry.ensure_usable()

        # Рабочие точки усилителей: заданные пользователем значения или рекомендация для ModCod
        self.transponder_backoff = resolve_backoff(
            transponder.kind,
            carrier.modcod,
            transponder.ibo_total_db,
            transponder.obo_total_db,
            transponder.carrier_count,
        )
        if transponder.backoff_is_typical and self.transponder_backoff.source == "input":
            self.transponder_backoff = replace(self.transponder_backoff, source="typical")
        self.hpa_backoff = resolve_backoff(uplink.hpa_type, carrier.modcod, None, uplink.hpa_output_backoff_db)
        if uplink.hpa_backoff_is_typical and self.hpa_backoff.source == "curve":
            self.hpa_backoff = replace(self.hpa_backoff, source="typical")
        self._clear_up = self._clear(uplink.site, self.uplink_geometry)
        self._clear_down = self._clear(downlink.site, self.downlink_geometry)
        self._cache: dict[tuple[str, float], Attenuation] = {}
        self._power_cap: float | None | object = _UNSET

        self._surface_k = downlink.mean_radiating_temperature_k or calculate_rain_mean_radiating_temperature_k(
            propagation.surface_temperature_k(downlink.site.location)
        )
        self.antenna_noise_is_automatic = downlink.antenna_noise_temperature_k is None
        # Шум антенны в ясную погоду: небо (газы, средняя радиационная температура 275 К) и земля с переливом 90·(1 − КПД)
        sky_k = calculate_clear_sky_antenna_noise(self._clear_down.gaseous_db, MEAN_RADIATING_TEMPERATURE_K)
        self.antenna_noise_k = (
            sky_k + calculate_ground_noise_k(downlink.site.efficiency)
            if downlink.antenna_noise_temperature_k is None
            else downlink.antenna_noise_temperature_k
        )
        # В дождь замирает только шум неба; земля и перелив лежат за антенной и дождём не ослабляются
        self._ground_noise_k = max(0.0, self.antenna_noise_k - sky_k)
        self._sky_noise_k = self.antenna_noise_k - self._ground_noise_k

    # --- helpers ---------------------------------------------------------------------

    def _clear(self, site: StationSite, geometry: LinkGeometry) -> Attenuation:
        loss = self.propagation.clear_sky_loss(
            site.frequency, geometry, site.location, PropagationConditions(99.0, polarization_tilt_deg=site.polarization_tilt_deg), site.antenna
        )
        return Attenuation.clear(loss.gaseous_db)

    def _faded(self, label: str, site: StationSite, geometry: LinkGeometry, unavailability_pct: float) -> Attenuation:
        key = (label, round(unavailability_pct, 9))
        if key not in self._cache:
            conditions = PropagationConditions(100.0 - unavailability_pct, polarization_tilt_deg=site.polarization_tilt_deg)
            self._cache[key] = Attenuation.from_path_loss(
                self.propagation.path_loss(site.frequency, geometry, site.location, conditions, site.antenna)
            )
        return self._cache[key]

    def _transponder_point(self, eirp_up_dbw: float) -> tuple[BackOff, float | None]:
        """
        Back-off and C/IM of the transponder for the carrier EIRP. Normally fixed; in the balanced mode the
        back-off follows the EIRP so that the carrier's power share equals its bandwidth share:
            IBO_total = IBO_carrier + 10·log10(share),  OBO_total from the amplifier characteristic,
        within two limits:
          * not deeper than the typical point (`balanced_obo_ceiling_db`): a link that needs less power leaves the rest
            of the transponder power unused (power share below the bandwidth share) instead of moving the whole
            transponder into a deep back-off that no operator would plan;
          * not closer to saturation than the ModCod allows for a lone carrier (`balanced_floor_at_modcod`) or than the
            fixed point of the methodology for a shared transponder (`balanced_floor_obo_db`): a link that needs more
            drive does not fit (power share above 100 %).
        """
        tp = self.transponder
        share = tp.balanced_bandwidth_share
        if share is None:
            return self.transponder_backoff, tp.c_over_im_db
        ibo_carrier = self.uplink_eirp_for_saturation_dbw - eirp_up_dbw
        ibo_balanced = ibo_carrier + 10 * math.log10(share)
        if tp.balanced_floor_obo_db is not None:
            floor = calculate_ibo_from_obo(tp.balanced_floor_obo_db, tp.kind, tp.carrier_count)
        elif tp.balanced_floor_at_modcod:
            floor = self.transponder_backoff.ibo_db
        else:
            floor = 0.0
        deepest = (
            max(floor, calculate_ibo_from_obo(tp.balanced_obo_ceiling_db, tp.kind, tp.carrier_count))
            if tp.balanced_obo_ceiling_db is not None
            else math.inf
        )
        source: BackoffSource
        if ibo_balanced > deepest:
            ibo_total, source = deepest, "spare_power"
        elif ibo_balanced < floor:
            ibo_total, source = floor, "power_limited"
        else:
            ibo_total, source = ibo_balanced, "balanced"
        backoff = BackOff(ibo_total, calculate_obo_from_ibo(ibo_total, tp.kind, tp.carrier_count), source)
        if tp.c_over_im_db is not None or not tp.c_over_im_follows_back_off:
            return backoff, tp.c_over_im_db
        return backoff, c_over_im_at_ibo_db(backoff.ibo_db, tp.kind, tp.c_over_im_band)

    def _cross_polar_c_over_i_db(
        self, site: StationSite, geometry: LinkGeometry, faded: Attenuation, unavailability_pct: float
    ) -> float:
        """C/I of the cross-polar carrier on one leg; +inf without frequency reuse."""
        reuse = self.frequency_reuse
        if reuse is None:
            return math.inf
        rain_xpd = self.propagation.rain_cross_polar_discrimination_db(
            site.frequency,
            geometry,
            PropagationConditions(100.0 - unavailability_pct, polarization_tilt_deg=site.polarization_tilt_deg),
            faded.rain_db,
        )
        return combine_cn_db(reuse.station_xpd_db, reuse.satellite_xpd_db, rain_xpd)

    def _fspl(self, site: StationSite, geometry: LinkGeometry) -> float:
        return calculate_fspl(site.frequency.ghz, geometry.slant_range.km)

    def _cnc_loop_delay_ms(self, cnc: CarrierInCarrierSpec) -> float:
        """Loop-back delay of the own carrier through a non-processing satellite, ms."""
        if cnc.loop_delay_ms is not None:
            return cnc.loop_delay_ms
        path_km = self.uplink_geometry.slant_range.km + self.downlink_geometry.slant_range.km
        return path_km / LIGHT_SPEED_KM_S * 1000.0

    def _demodulator_level_dbw(self, eirp_down_dbw: float, att_down: Attenuation) -> float:
        """Carrier power at the demodulator input (after antenna gain, coupling, pointing and downlink path losses), dBW."""
        site = self.downlink.site
        return (
            eirp_down_dbw
            - site.mispoint_loss_db
            - self._fspl(site, self.downlink_geometry)
            - att_down.total_db
            - site.other_losses_db
            + site.gain_dbi
            - site.coupling_loss_db
        )

    def _cnc_level_ratio_db(self, eirp_down_dbw: float, att_down: Attenuation) -> float:
        """r = foreign carrier level − own loop-back carrier level at the demodulator input, dB."""
        cnc = self.carrier.carrier_in_carrier
        assert cnc is not None
        other_eirp = eirp_down_dbw if cnc.other_downlink_eirp_dbw is None else cnc.other_downlink_eirp_dbw
        own_level = self._demodulator_level_dbw(eirp_down_dbw, att_down)
        other_level = self._demodulator_level_dbw(other_eirp, att_down)
        return other_level - own_level

    # --- static quantities -----------------------------------------------------------

    def planned_load_eirp_dbw(self) -> float:
        """
        Clear-sky EIRP of a carrier in a loading plan: N equal carriers (the number of the transponder) each take 1/N of the
        power of the transponder, so the carrier's input back-off is the transponder's plus 10·lg N. The operating point of
        the transponder is the given or the fixed one, not the one that follows the link.
        """
        return (
            self.uplink_eirp_for_saturation_dbw
            - self.transponder_backoff.ibo_db
            - 10 * math.log10(self.transponder.carrier_count)
        )

    @property
    def uplink_eirp_for_saturation_dbw(self) -> float:
        site = self.uplink.site
        return uplink_eirp_for_saturation_dbw(
            self.transponder.effective_sfd_dbw_m2,
            self.uplink_geometry.slant_range.km,
            self._clear_up.total_db + site.mispoint_loss_db + site.other_losses_db,
        )

    def _system_noise_k(self, rain_and_cloud_db: float, surface_temperature_k: float) -> float:
        """
        System noise temperature at the LNB input (SatMaster's chain, verified on its reports to 0.05 K in clear sky):
            T = [ (T_sky + T_cosmic)/L_rain + T_m·(1 − 1/L_rain) + T_ground ] / L_c + T0·(1 − 1/L_c) + T_LNB
        with the coupling (feed) loss L_c: the antenna noise passes through it like the signal, the feed adds its own
        thermal noise. In rain the absorption L_rain of rain and clouds attenuates the noise of the sky and radiates T_m;
        the noise of the ground and the spillover (T_antenna = T_sky + T_ground) lies behind the antenna: rain does not
        touch it (SatMaster Pro reports with an antenna efficiency of 3.5 %…65 %: the rain temperature is then the same).
        """
        site = self.downlink.site
        loss = 10 ** (site.coupling_loss_db / 10)
        inverse_sky = 10 ** (-rain_and_cloud_db / 10)
        antenna_k = (self._sky_noise_k + COSMIC_BACKGROUND_K) * inverse_sky + surface_temperature_k * (1 - inverse_sky) + self._ground_noise_k
        return antenna_k / loss + self.downlink.reference_temperature_k * (1 - 1 / loss) + self.downlink.lnb_temperature

    # --- evaluation ------------------------------------------------------------------

    def evaluate(
        self,
        eirp_up_dbw: float,
        uplink_unavailability_pct: float | None = None,
    ) -> BudgetResult:
        """Budget for a given clear-sky uplink carrier EIRP."""
        p_up, p_down = self._split(uplink_unavailability_pct)
        faded_up = self._faded("up", self.uplink.site, self.uplink_geometry, p_up)
        faded_down = self._faded("down", self.downlink.site, self.downlink_geometry, p_down)
        clear_up, clear_down = self._clear_up, self._clear_down
        surface_k = self._surface_k

        situations = {
            "Clear": (clear_up, clear_down),
            "Rain Up": (faded_up, clear_down),
            "Rain Dn": (clear_up, faded_down),
        }
        t_clear = self._system_noise_k(0.0, surface_k)
        point = self._transponder_point(eirp_up_dbw)
        xpd_up = self._rain_xpd_db(self.uplink.site, self.uplink_geometry, faded_up, p_up)
        xpd_down = self._rain_xpd_db(self.downlink.site, self.downlink_geometry, faded_down, p_down)
        cases = tuple(
            self._case(
                name,
                eirp_up_dbw,
                att_up,
                att_down,
                t_clear,
                surface_k,
                (
                    self._cross_polar_c_over_i_db(self.uplink.site, self.uplink_geometry, att_up, p_up),
                    self._cross_polar_c_over_i_db(self.downlink.site, self.downlink_geometry, att_down, p_down),
                ),
                point,
            )
            for name, (att_up, att_down) in situations.items()
        )
        clear = cases[0]
        cnc_reasons: list[str] = []
        if self.carrier.carrier_in_carrier is not None:
            cnc = self.carrier.carrier_in_carrier
            other_rs = cnc.other_symbol_rate_sps if cnc.other_symbol_rate_sps is not None else self.carrier.symbol_rate_sps
            delay_ms = self._cnc_loop_delay_ms(cnc)
            for case in cases:
                r = case.end_to_end.cnc_level_ratio_db
                assert r is not None
                for reason in cnc_support_reasons(
                    self.carrier.modcod.modulation, r, self.carrier.symbol_rate_sps, other_rs, delay_ms
                ):
                    if reason not in cnc_reasons:
                        cnc_reasons.append(reason)
        return BudgetResult(
            uplink_unavailability_pct=p_up,
            downlink_unavailability_pct=p_down,
            transponder_backoff=point[0],
            hpa_backoff=self.hpa_backoff,
            antenna_noise_k=self.antenna_noise_k,
            antenna_noise_is_automatic=self.antenna_noise_is_automatic,
            lnb_is_automatic=self.downlink.lnb_is_automatic,
            saturation=self._saturation(clear),
            uplink_general=self._general(self.uplink.site, self.uplink_geometry, p_up, xpd_up),
            downlink_general=self._general(self.downlink.site, self.downlink_geometry, p_down, xpd_down),
            cases=cases,
            station_power=self._station_power(eirp_up_dbw),
            space_segment=self._space_segment(clear, point[0]),
            cnc_unsupported_reasons=tuple(cnc_reasons),
        )

    def split_bounds(self) -> tuple[float, float]:
        """Range of the uplink unavailability (%) in which both legs stay inside the ITU-R model (0.001…5 %)."""
        # Чуть внутри границы 0.001 %, чтобы погрешность округления не вывела участок за пределы модели
        low = 0.0011
        high = min(4.99, split_unavailability(self.availability.overall_pct, low))
        return low, high

    def _split(self, uplink_unavailability_pct: float | None) -> tuple[float, float]:
        total = 100.0 - self.availability.overall_pct
        if uplink_unavailability_pct is None and self.availability.uplink_pct is not None:
            uplink_unavailability_pct = 100.0 - self.availability.uplink_pct
        if uplink_unavailability_pct is None:
            uplink_unavailability_pct = total / 2
        return uplink_unavailability_pct, split_unavailability(self.availability.overall_pct, uplink_unavailability_pct)

    def _case(
        self,
        name: str,
        eirp_up_dbw: float,
        att_up: Attenuation,
        att_down: Attenuation,
        t_clear: float,
        surface_k: float,
        cross_polar_db: tuple[float, float] = (math.inf, math.inf),
        point: tuple[BackOff, float | None] | None = None,
    ) -> CaseResult:
        up_site, down_site = self.uplink.site, self.downlink.site
        carrier, tp = self.carrier, self.transponder
        backoff, c_over_im = point or (self.transponder_backoff, tp.c_over_im_db)
        ibo_total, obo_total = backoff.ibo_db, backoff.obo_db
        nb = carrier.noise_bandwidth_dbhz
        clear_up_att = self._clear_up.total_db

        # --- uplink ---
        fade_up = att_up.total_db - clear_up_att
        control = min(self.uplink.power_control_db, max(0.0, fade_up))
        eirp = eirp_up_dbw + control
        ibo_pc = self.uplink_eirp_for_saturation_dbw - eirp + fade_up
        ibo_pc_clear = self.uplink_eirp_for_saturation_dbw - eirp_up_dbw
        c_no_up = thermal_c_over_no_dbhz(
            eirp,
            up_site.mispoint_loss_db + self._fspl(up_site, self.uplink_geometry) + att_up.total_db + up_site.other_losses_db,
            tp.g_over_t_uplink_db_k,
        )
        up_interference = InterferenceBreakdown(
            interference_c_over_i_db(self.uplink.interference.adjacent_channel_dbhz, nb, ibo_pc),
            interference_c_over_i_db(self.uplink.interference.adjacent_satellite_dbhz, nb, ibo_pc),
            # Совместно-канальная помеха идёт тем же путём, что и несущая, и замирает вместе с ней
            interference_c_over_i_db(self.uplink.interference.co_channel_dbhz, nb, ibo_pc_clear),
            # C/IMo усилителя — к несущей при его насыщении; на рабочей точке несущая ниже на выходной бэк-офф HPA,
            # а общая мощность делится между несущими HPA: C/IM падает на 10·lg N (отчёты SatMaster, N = 4: −6.02 дБ)
            self.uplink.hpa_c_over_imo_dbhz - nb - self.hpa_backoff.obo_db - 10 * math.log10(self.uplink.carriers_per_hpa),
            cross_polar_db[0],
        )
        c_n_up = c_no_up - nb
        c_ni_up = combine_cn_db(c_n_up, up_interference.total_db)
        eta_db = 10 * math.log10(carrier.modcod.spectral_efficiency)

        # --- transponder ---
        # от рабочей точки выход меняется вслед за входом, но выше насыщения не поднимается: несущая, поданная сильнее
        # насыщения (IBO на несущую < 0), получает всю мощность транспондера, лишняя мощность uplink лишь держит его в
        # насыщении при замирании на uplink (в отчётах SatMaster несущая не заходит дальше рабочей точки)
        obo_pc = max(0.0, obo_total + (ibo_pc - ibo_total))
        eirp_pc = tp.eirp_saturation_dbw - obo_pc
        # у одной несущей других несущих нет: при её замирании её собственные искажения не растут, снижать нечего
        if tp.c_over_im_falls_with_fade and c_over_im is not None and tp.carrier_count > 1:
            # несущая ослабла на (замирание − компенсация), остальные несущие и шум интермодуляции прежние
            c_over_im -= max(0.0, ibo_pc - ibo_pc_clear)

        # --- downlink ---
        t_sys = self._system_noise_k(att_down.noise_producing_db, surface_k)
        g_over_t = down_site.gain_dbi - down_site.coupling_loss_db - 10 * math.log10(t_sys)
        noise_increase = 10 * math.log10(t_sys / t_clear)
        # Деградация нисходящей линии (DND): дополнительное затухание относительно ясного неба + рост шума
        degradation = att_down.total_db - self._clear_down.total_db + noise_increase
        c_no_down = thermal_c_over_no_dbhz(
            eirp_pc,
            down_site.mispoint_loss_db + self._fspl(down_site, self.downlink_geometry) + att_down.total_db + down_site.other_losses_db,
            g_over_t,
        )
        down_interference = InterferenceBreakdown(
            interference_c_over_i_db(self.downlink.interference.adjacent_channel_dbhz, nb, obo_pc),
            interference_c_over_i_db(self.downlink.interference.adjacent_satellite_dbhz, nb, obo_pc),
            interference_c_over_i_db(
                self.downlink.interference.co_channel_dbhz, nb, max(0.0, obo_total + (ibo_pc_clear - ibo_total))
            ),
            math.inf if c_over_im is None else c_over_im,
            cross_polar_db[1],
        )
        c_n_down = c_no_down - nb
        c_ni_down = combine_cn_db(c_n_down, down_interference.total_db)

        # --- end to end ---
        total_interference = InterferenceBreakdown(
            combine_cn_db(up_interference.adjacent_channel_db, down_interference.adjacent_channel_db),
            combine_cn_db(up_interference.adjacent_satellite_db, down_interference.adjacent_satellite_db),
            combine_cn_db(up_interference.co_channel_db, down_interference.co_channel_db),
            combine_cn_db(up_interference.intermodulation_db, down_interference.intermodulation_db),
            combine_cn_db(up_interference.cross_polar_db, down_interference.cross_polar_db),
        )
        c_no_total = combine_cn_db(c_no_up, c_no_down)
        c_n_total = c_no_total - nb
        c_i_total = total_interference.total_db
        c_ni_total = combine_cn_db(c_n_total, c_i_total)
        net = c_ni_total - carrier.implementation_loss_db - carrier.system_margin_db
        required_es_n0 = carrier.required_es_n0_db
        cnc_ratio: float | None = None
        cnc_delta: float | None = None
        if carrier.carrier_in_carrier is not None:
            cnc_ratio = self._cnc_level_ratio_db(eirp_pc, att_down)
            try:
                cnc_delta = cnc_degradation_db(carrier.modcod.modulation, cnc_ratio)
            except ValueError:
                cnc_delta = 0.0  # модуляции нет в таблице CDM-760 — это отмечено в cnc_unsupported_reasons и validity
            required_es_n0 += cnc_delta

        # --- EIRP density ---
        density = EirpDensity(
            flange_transmit_dbw_hz=eirp - up_site.gain_dbi - nb,
            satellite_dbw_hz=eirp_pc - nb,
            flange_receive_dbw_hz=(
                eirp_pc
                - down_site.mispoint_loss_db
                - self._fspl(down_site, self.downlink_geometry)
                - self._clear_down.total_db
                + down_site.gain_dbi
                - nb
                - degradation
            ),
        )

        return CaseResult(
            name=name,
            uplink=UplinkCase(
                eirp_dbw=eirp,
                power_control_used_db=control,
                ibo_total_db=ibo_total,
                ibo_per_carrier_db=ibo_pc,
                mispoint_db=up_site.mispoint_loss_db,
                fspl_db=self._fspl(up_site, self.uplink_geometry),
                attenuation=att_up,
                other_losses_db=up_site.other_losses_db,
                c_over_no_dbhz=c_no_up,
                c_over_n_db=c_n_up,
                interference=up_interference,
                c_over_ni_db=c_ni_up,
                eb_over_nio_db=c_ni_up - eta_db,
            ),
            downlink=DownlinkCase(
                eirp_saturation_dbw=tp.eirp_saturation_dbw,
                obo_total_db=obo_total,
                obo_per_carrier_db=obo_pc,
                eirp_per_carrier_dbw=eirp_pc,
                mispoint_db=down_site.mispoint_loss_db,
                fspl_db=self._fspl(down_site, self.downlink_geometry),
                attenuation=att_down,
                other_losses_db=down_site.other_losses_db,
                noise_increase_db=noise_increase,
                degradation_db=degradation,
                system_noise_k=t_sys,
                g_over_t_db_k=g_over_t,
                c_over_no_dbhz=c_no_down,
                c_over_n_db=c_n_down,
                interference=down_interference,
                c_over_ni_db=c_ni_down,
                eb_over_nio_db=c_ni_down - eta_db,
            ),
            end_to_end=EndToEndCase(
                c_over_no_dbhz=c_no_total,
                c_over_n_db=c_n_total,
                interference=total_interference,
                c_over_i_db=c_i_total,
                c_over_n0io_dbhz=c_ni_total + nb,
                c_over_ni_db=c_ni_total,
                eb_over_nio_db=c_ni_total - eta_db,
                implementation_loss_db=carrier.implementation_loss_db,
                system_margin_db=carrier.system_margin_db,
                net_es_over_nio_db=net,
                required_es_over_nio_db=required_es_n0,
                excess_margin_db=net - required_es_n0,
                cnc_level_ratio_db=cnc_ratio,
                cnc_degradation_db=cnc_delta,
            ),
            eirp_density=density,
        )

    def _saturation(self, clear: CaseResult) -> SaturationResult:
        up_site, down_site = self.uplink.site, self.downlink.site
        e_sat_up = self.uplink_eirp_for_saturation_dbw
        up = thermal_c_over_no_dbhz(
            e_sat_up,
            up_site.mispoint_loss_db
            + self._fspl(up_site, self.uplink_geometry)
            + self._clear_up.total_db
            + up_site.other_losses_db,
            self.transponder.g_over_t_uplink_db_k,
        )
        down = thermal_c_over_no_dbhz(
            self.transponder.eirp_saturation_dbw,
            down_site.mispoint_loss_db
            + self._fspl(down_site, self.downlink_geometry)
            + self._clear_down.total_db
            + down_site.other_losses_db,
            clear.downlink.g_over_t_db_k,
        )
        return SaturationResult(
            gain_1m2_db=gain_1m2_db(up_site.frequency.ghz),
            uplink_c_over_no_dbhz=up,
            downlink_c_over_no_dbhz=down,
            total_c_over_no_dbhz=combine_cn_db(up, down),
            uplink_eirp_for_saturation_dbw=e_sat_up,
        )

    def _rain_xpd_db(self, site: StationSite, geometry: LinkGeometry, faded: Attenuation, unavailability_pct: float) -> float:
        """Cross-polar discrimination in rain (ITU-R P.618) on one leg; +inf without rain."""
        if faded.rain_db <= 0:
            return math.inf
        return self.propagation.rain_cross_polar_discrimination_db(
            site.frequency,
            geometry,
            PropagationConditions(100.0 - unavailability_pct, polarization_tilt_deg=site.polarization_tilt_deg),
            faded.rain_db,
        )

    def _general(
        self, site: StationSite, geometry: LinkGeometry, unavailability_pct: float, xpd: float
    ) -> LegGeneral:
        availability = 100.0 - unavailability_pct
        worst_month_unavailability = worst_month_unavailability_pct(unavailability_pct)
        assert geometry.azimuth is not None
        return LegGeneral(
            elevation_deg=geometry.elevation.degrees,
            azimuth_deg=geometry.azimuth.degrees,
            distance_km=geometry.slant_range.km,
            delay_s=geometry.slant_range.km / LIGHT_SPEED_KM_S,
            antenna_efficiency_pct=site.efficiency * 100,
            antenna_gain_dbi=site.gain_dbi,
            availability_pct=availability,
            downtime_hours=link_downtime_hours(availability, HOURS_PER_YEAR),
            worst_month_availability_pct=100.0 - worst_month_unavailability,
            worst_month_downtime_hours=link_downtime_hours(100.0 - worst_month_unavailability, HOURS_PER_MONTH),
            xpd_rain_db=xpd,
        )

    def _station_power(self, eirp_up_dbw: float) -> StationPower:
        up = self.uplink
        total_eirp = eirp_up_dbw + up.power_control_db
        # как SatMaster: мощность на фланце — на несущую в ясную погоду, а HPA рассчитан с запасом на всю регулировку
        # мощности (Total EIRP required = EIRP + power control; отчёт 92: 10.65 дБВт на фланце, HPA 462.5 Вт при 10 дБ)
        flange = eirp_up_dbw - up.site.gain_dbi
        hpa_dbw = (
            flange + up.power_control_db + self.hpa_backoff.obo_db + up.site.coupling_loss_db + 10 * math.log10(up.carriers_per_hpa)
        )
        return StationPower(
            eirp_per_carrier_dbw=eirp_up_dbw,
            power_control_db=up.power_control_db,
            total_eirp_dbw=total_eirp,
            antenna_gain_dbi=up.site.gain_dbi,
            flange_power_dbw=flange,
            hpa_output_backoff_db=self.hpa_backoff.obo_db,
            waveguide_loss_db=up.site.coupling_loss_db,
            carriers_per_hpa=up.carriers_per_hpa,
            hpa_power_dbw=hpa_dbw,
        )

    def _space_segment(self, clear: CaseResult, backoff: BackOff) -> SpaceSegment:
        carrier, tp = self.carrier, self.transponder
        transponder_power_dbw = tp.eirp_saturation_dbw - backoff.obo_db
        power_fraction = 10 ** ((clear.downlink.eirp_per_carrier_dbw - transponder_power_dbw) / 10)
        bandwidth_fraction = carrier.allocated_bandwidth_hz / tp.bandwidth.hz
        power_equivalent_bw = power_fraction * tp.bandwidth.hz
        limited_by = "Power" if power_fraction >= bandwidth_fraction else "Bandwidth"
        effective_bw = max(carrier.allocated_bandwidth_hz, power_equivalent_bw)
        return SpaceSegment(
            overall_availability_pct=self.availability.overall_pct,
            information_rate_bps=carrier.information_rate_bps,
            information_rate_with_overhead_bps=carrier.information_rate_with_overhead_bps,
            transmit_rate_bps=carrier.transmit_rate_bps,
            symbol_rate_sps=carrier.symbol_rate_sps,
            noise_bandwidth_dbhz=carrier.noise_bandwidth_dbhz,
            occupied_bandwidth_hz=carrier.occupied_bandwidth_hz,
            minimum_allocated_bandwidth_hz=carrier.minimum_allocated_bandwidth_hz,
            allocated_bandwidth_hz=carrier.allocated_bandwidth_hz,
            link_efficiency_bps_hz=carrier.information_rate_bps / effective_bw,
            bandwidth_used_pct=bandwidth_fraction * 100,
            used_power_dbw=clear.downlink.eirp_per_carrier_dbw,
            power_used_pct=power_fraction * 100,
            max_carriers=1.0 / max(power_fraction, bandwidth_fraction),
            limited_by=limited_by,
            power_equivalent_bandwidth_hz=power_equivalent_bw,
        )

    # --- sizing ------------------------------------------------------------------------

    def _worst_excess(self, eirp_up_dbw: float, uplink_unavailability_pct: float) -> float:
        return self.evaluate(eirp_up_dbw, uplink_unavailability_pct).worst_excess_margin_db

    def power_cap_eirp(self) -> float | None:
        """
        The clear-sky carrier EIRP at which the carrier takes all the power of the transponder (power used 100 %), or
        None when even a very strong uplink does not get there. A transponder cannot give more: SatMaster stops its
        search for the minimal power at this point and prints the negative margin that is left.
        """
        if self._power_cap is _UNSET:
            low, high = 20.0, 120.0
            split = self._split(None)[0]
            if self.evaluate(high, split).space_segment.power_used_pct <= 100.0:
                self._power_cap = None
            else:
                for _ in range(60):
                    mid = (low + high) / 2
                    if self.evaluate(mid, split).space_segment.power_used_pct > 100.0:
                        high = mid
                    else:
                        low = mid
                self._power_cap = low
        return self._power_cap  # type: ignore[return-value]

    def _bounded_by_transponder(self, eirp_up_dbw: float) -> float:
        """The EIRP, but not more than the transponder can carry (`power_cap_eirp`): the margin then stays negative."""
        cap = self.power_cap_eirp()
        return eirp_up_dbw if cap is None else min(eirp_up_dbw, cap)

    def _required_eirp_for_split(self, uplink_unavailability_pct: float) -> float:
        """
        Smallest clear-sky EIRP for which both rain situations keep a non-negative margin. When even a very powerful
        uplink (`SIZING_EIRP_CEILING_DBW`) leaves the margin negative — the link is limited by interference,
        intermodulation or the downlink, more uplink power does not help — the result is the ceiling plus the deficit in
        dB: above the ceiling means "not reachable", and the larger, the farther from reachable (the search for the
        split minimises this).
        """
        low, high = SIZING_EIRP_FLOOR_DBW, SIZING_EIRP_CEILING_DBW
        at_ceiling = self._worst_excess(high, uplink_unavailability_pct)
        if at_ceiling < 0:
            return high - at_ceiling
        if self._worst_excess(low, uplink_unavailability_pct) >= 0:
            return low
        for _ in range(60):
            mid = (low + high) / 2
            if self._worst_excess(mid, uplink_unavailability_pct) >= 0:
                high = mid
            else:
                low = mid
        return high

    def _saturating_eirp(self, uplink_unavailability_pct: float) -> float:
        """The EIRP beyond which more power no longer improves the worst margin (within 0.05 dB of its value at the ceiling)."""
        low, high = SIZING_EIRP_FLOOR_DBW, SIZING_EIRP_CEILING_DBW
        target = self._worst_excess(high, uplink_unavailability_pct) - UNREACHABLE_TOLERANCE_DB
        if self._worst_excess(low, uplink_unavailability_pct) >= target:
            return low
        for _ in range(60):
            mid = (low + high) / 2
            if self._worst_excess(mid, uplink_unavailability_pct) >= target:
                high = mid
            else:
                low = mid
        return high

    def _size(self) -> tuple[float, float, bool]:
        """(EIRP, uplink unavailability, reachable): the sizing; when the requirement is not reachable, the EIRP that gets closest."""
        if self.availability.uplink_pct is not None:
            best = 100.0 - self.availability.uplink_pct
        else:
            lo, hi = self.split_bounds()
            golden = (math.sqrt(5) - 1) / 2
            a, b = lo, hi
            c, d = b - golden * (b - a), a + golden * (b - a)
            fc, fd = self._required_eirp_for_split(c), self._required_eirp_for_split(d)
            for _ in range(40):
                if fc < fd:
                    b, d, fd = d, c, fc
                    c = b - golden * (b - a)
                    fc = self._required_eirp_for_split(c)
                else:
                    a, c, fc = c, d, fd
                    d = a + golden * (b - a)
                    fd = self._required_eirp_for_split(d)
            best = (a + b) / 2
        # Разбиение ищется по мощности, которая нужна для нулевого запаса, а уже потом она ограничивается транспондером
        needed = self._required_eirp_for_split(best)
        if needed <= SIZING_EIRP_CEILING_DBW:
            return self._bounded_by_transponder(needed), best, True
        return self._bounded_by_transponder(self._saturating_eirp(best)), best, False

    def size_uplink_eirp(self) -> tuple[float, float]:
        """
        The minimal carrier EIRP and the uplink/downlink split of the unavailability that reach the
        required Es/No in both rain situations. Returns (eirp_dbw, uplink_unavailability_pct). When the requirement
        cannot be reached with any uplink power, the EIRP is the one beyond which power no longer helps (see `sized`).
        """
        eirp, p_up, _ = self._size()
        return eirp, p_up

    def eirp_for_hpa_power_w(self, hpa_power_w: float) -> float:
        """Clear-sky carrier EIRP that an HPA of the given power delivers (inverse of the station power chain)."""
        validate_positive_finite(hpa_power_w=hpa_power_w)
        up = self.uplink
        flange_dbw = (
            10 * math.log10(hpa_power_w)
            - self.hpa_backoff.obo_db
            - up.site.coupling_loss_db
            - 10 * math.log10(up.carriers_per_hpa)
        )
        return flange_dbw + up.site.gain_dbi - up.power_control_db

    def balanced_split(self, eirp_up_dbw: float) -> float:
        """
        Uplink share of the unavailability (%) that equalises the margins of the two rain situations
        for a given EIRP — the split that gives the link its best worst-case margin.
        """
        if self.availability.uplink_pct is not None:
            return 100.0 - self.availability.uplink_pct
        low, high = self.split_bounds()

        def imbalance(p_up: float) -> float:
            r = self.evaluate(eirp_up_dbw, p_up)
            return r.case("Rain Up").end_to_end.excess_margin_db - r.case("Rain Dn").end_to_end.excess_margin_db

        if imbalance(low) >= 0:
            return low
        if imbalance(high) <= 0:
            return high
        for _ in range(60):
            mid = (low + high) / 2
            if imbalance(mid) < 0:
                low = mid
            else:
                high = mid
        return (low + high) / 2

    def sized(self) -> BudgetResult:
        """
        Budget at the minimal EIRP (the "MIN" HPA power of the report). A requirement that no uplink power can reach is not
        an error: like SatMaster the program prints what is reachable (the margin stays negative) and marks the result
        `sizing_unreachable`, the validity notes say which terms limit it.
        """
        eirp, p_up, reachable = self._size()
        result = self.evaluate(eirp, p_up)
        return result if reachable else replace(result, sizing_unreachable=True)

