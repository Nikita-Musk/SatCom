
from typing import Literal

from pydantic import BaseModel, Field

class AmplifierParams(BaseModel):
    """Power amplifier operated with back-off; tx_power_w is then its saturated power."""
    type: Literal["TWTA", "SSPA"] = Field("TWTA", description="Amplifier technology")
    ibo_db: float | None = Field(None, ge=0, description="Input back-off in dB; recommended value for the ModCod if omitted")

class TransmitSide(BaseModel):
    tx_power_w: float = Field(..., gt=0, description="TX power in Watts (saturated power if an amplifier is given)")
    tx_losses_db: float = Field(0.0, ge=0, description="Feedline losses in dB")
    antenna_diameter_m: float = Field(..., gt=0, description="Antenna diameter in meters")
    antenna_efficiency: float = Field(0.65, gt=0, le=1.0, description="Antenna efficiency 0-1")
    pointing_error_deg: float = Field(0.0, ge=0, description="Antenna pointing error in degrees")
    polarization_error_deg: float = Field(0.0, ge=0, le=89.9, description="Polarization mismatch in degrees")
    amplifier: AmplifierParams | None = None

class ReceiveSide(BaseModel):
    antenna_diameter_m: float = Field(..., gt=0, description="Antenna diameter in meters")
    antenna_efficiency: float = Field(0.65, gt=0, le=1.0, description="Antenna efficiency 0-1")
    noise_figure_db: float = Field(..., ge=0, description="LNB noise figure in dB")
    line_loss_db: float = Field(0.0, ge=0, description="Feedline loss antenna→receiver")
    antenna_noise_temp_k: float = Field(35.0, gt=0, description="Antenna noise temperature in K (clear sky)")
    pointing_error_deg: float = Field(0.0, ge=0, description="Antenna pointing error in degrees")
    polarization_error_deg: float = Field(0.0, ge=0, le=89.9, description="Polarization mismatch in degrees")

class GroundStationParams(BaseModel):
    latitude_deg: float = Field(..., ge=-90, le=90, description="Ground station latitude in degrees")
    longitude_deg: float = Field(..., ge=-180, le=180, description="Ground station longitude in degrees")
    altitude_m: float = Field(0.0, ge=0, description="Ground station altitude in meters")

class SatelliteParams(BaseModel):
    """Параметры спутника в точке расположения станции (из карты или вводятся вручную)."""
    eirp_dbw: float = Field(..., description="Satellite EIRP towards the station (downlink), dBW")
    g_over_t_db_k: float = Field(..., description="Satellite G/T towards the station (uplink), dB/K")

class SatellitePositionParams(BaseModel):
    longitude_deg: float = Field(..., ge=-180, le=180, description="Satellite longitude in degrees" )
    altitude_km: float = Field(35786.0, gt=0, description="Satellite altitude in kilometers")

class PropagationParams(BaseModel):
    ground_station: GroundStationParams
    satellite_position: SatellitePositionParams
    availability_pct: float = Field(99.9, gt=0, le=100, description="Link availability percentage")
    polarization_tilt_deg: float = Field(45.0, ge=0, le=90, description="Polarization tilt vs horizontal (45 = circular)")
    elevation_deg: float | None = Field(None, ge=0, le=90, description="Elevation in deg (optional manual override)")
    slant_range_km: float | None = Field(None, gt=0, description="Slant range in km (calculated or entered manually)")

class LinkParams(BaseModel):
    uplink_frequency_ghz: float = Field(..., gt=0, description="Uplink carrier frequency in GHz")
    downlink_frequency_ghz: float = Field(..., gt=0, description="Downlink carrier frequency in GHz")
    bandwidth_hz: float = Field(..., gt=0, description="Signal bandwidth in Hz")
    modem_id: int | None = Field(None, description="Modem whose ModCod table is used; DVB-S2 standard if omitted")
    modulation: str = Field(..., description="Modulation, e.g. QPSK, 8PSK, 16APSK (checked against the ModCod catalog)")
    fec_rate: str = Field(..., description="FEC code rate, e.g. 3/4")
    implementation_margin_db: float = Field(1.0, ge=0, description="Implementation margin in dB")
    roll_off_factor: float = Field(0.20, ge=0.05, le=0.35, description="Roll-off factor")

class InterferenceParams(BaseModel):
    """An interferer with a known total C/I (e.g. from coordination data) and its spectral extent."""
    name: str = Field(..., min_length=1, max_length=60)
    c_over_i_db: float = Field(..., description="Total carrier power / total interferer power, dB")
    bandwidth_mhz: float | None = Field(None, gt=0, description="Interferer bandwidth, MHz; the carrier bandwidth if omitted")
    center_offset_mhz: float = Field(0.0, description="Interferer centre minus carrier centre, MHz")

class AdjacentSatelliteParams(BaseModel):
    """A carrier of a neighbouring GSO satellite received through the station antenna sidelobes (downlink)."""
    name: str | None = Field(None, max_length=60)
    longitude_deg: float = Field(..., ge=-180, le=180)
    eirp_dbw: float = Field(..., description="EIRP of the neighbour's carrier towards the station, dBW")
    bandwidth_mhz: float | None = Field(None, gt=0, description="Bandwidth of that carrier, MHz; the wanted carrier bandwidth if omitted")
    center_offset_mhz: float = Field(0.0, description="Centre frequency offset from the wanted carrier, MHz")
    orthogonal_polarization: bool = Field(False, description="The neighbour transmits in the opposite polarization")

class FrequencyReuseParams(BaseModel):
    """Both polarizations of the wanted satellite carry the same frequencies (cross-polar interference)."""
    station_xpd_db: float = Field(30.0, gt=0, description="Cross-polar discrimination of the station antenna on axis, dB")
    satellite_xpd_db: float = Field(30.0, gt=0, description="Cross-polar discrimination of the satellite antenna, dB")

class LinkBudgetRequest(BaseModel):
    transmit_side: TransmitSide
    receive_side: ReceiveSide
    satellite: SatelliteParams
    propagation: PropagationParams
    link_params: LinkParams
    interference: list[InterferenceParams] = Field(default_factory=list)
    adjacent_satellites: list[AdjacentSatelliteParams] = Field(default_factory=list)
    frequency_reuse: FrequencyReuseParams | None = None
    antenna_pattern: Literal["ITU-R S.580-6", "ITU-R S.465-6"] = Field(
        "ITU-R S.580-6", description="Station antenna sidelobe pattern used for adjacent-satellite interference"
    )

class AmplifierResult(BaseModel):
    type: str
    saturated_power_dbw: float
    ibo_db: float
    obo_db: float
    output_power_dbw: float

class StationLossesResult(BaseModel):
    pointing_db: float
    polarization_db: float

class TransmitResult(BaseModel):
    tx_power_dbw: float
    antenna_gain_dbi: float
    eirp_dbw: float  # номинальный, без потерь на наведение и поляризацию
    amplifier: AmplifierResult | None = None

class PathResult(BaseModel):
    fspl_db: float
    atmospheric_loss_db: float  # газы
    rain_loss_db: float
    cloud_loss_db: float
    scintillation_loss_db: float
    atmospheric_total_db: float  # суммарное затухание в атмосфере по ITU-R P.618 §2.5
    total_path_loss_db: float

class ReceiveResult(BaseModel):
    antenna_gain_dbi: float
    antenna_noise_temp_k: float  # с учётом шума неба от дождя при заданной доступности
    receive_noise_temp_k: float
    system_noise_temp_k: float
    g_over_t_db_k: float  # с учётом дождя
    g_over_t_clear_sky_db_k: float

class UplinkResult(BaseModel):
    frequency_ghz: float
    transmit: TransmitResult
    path: PathResult
    losses: StationLossesResult
    satellite_g_over_t_db_k: float
    cn_db: float

class DownlinkResult(BaseModel):
    frequency_ghz: float
    satellite_eirp_dbw: float
    path: PathResult
    losses: StationLossesResult
    receive: ReceiveResult
    cn_db: float

class ContributionResult(BaseModel):
    name: str
    cn_db: float | None  # None — помеха вне полосы несущей, шума не добавляет
    overlap_pct: float = 100.0  # доля мощности помехи, попавшая в полосу несущей
    note: str = ""

class PerformanceResult(BaseModel):
    cn_uplink_db: float  # тепловой C/N
    cn_downlink_db: float
    contributions: list[ContributionResult]  # все слагаемые шума (uplink, downlink, помехи)
    cn_db: float  # суммарный C/N со всеми помехами
    cn0_db_hz: float
    symbol_rate_msps: float
    bit_rate_mbps: float
    eb_n0_db: float
    required_eb_n0_db: float
    implementation_margin_db: float
    link_margin_db: float
    is_viable: bool # link_margin > 0

class GeometryResult(BaseModel):
    elevation_deg: float
    azimuth_deg: float | None
    slant_range_km: float
    propagation_delay_ms: float

class LinkBudgetResponse(BaseModel):
    geometry: GeometryResult
    uplink: UplinkResult
    downlink: DownlinkResult
    performance: PerformanceResult



