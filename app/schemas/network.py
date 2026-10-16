"""
API schemas of the network calculation (phase 7): several stations, several carriers in one transponder.

The network is a set of ordinary single-carrier budgets (`BudgetRequest`) that share a transponder: the topology says which
carriers there are, the program sizes them so that bandwidth and power of the transponder are used in balance. The report is a
summary table, one row per direction, and the full budget of every carrier.
"""
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.budget import (
    AdjacentSatelliteParams,
    AvailabilityParams,
    BudgetResponse,
    FrequencyReuseParams,
    InterferenceDensityParams,
    SatelliteBudgetParams,
    ValidityNoteDto,
)

Topology = Literal["point_to_point"]
Task = Literal["rates_given", "fill_transponder"]


class NetworkStationParams(BaseModel):
    """A station of the network: one dish used to transmit and to receive (two frequencies)."""

    name: str = Field(..., min_length=1, max_length=40, description="Unique name of the station in the network (HUB, VSAT-1, A, B …)")
    latitude_deg: float = Field(..., ge=-90, le=90)
    longitude_deg: float = Field(..., ge=-180, le=180)
    altitude_m: float | None = Field(None, ge=0, description="Height above sea level, m; AUTO: ITU-R P.1511 map")
    antenna_diameter_m: float = Field(..., gt=0)
    tx_frequency_ghz: float = Field(..., gt=0, description="Uplink frequency of the carriers this station sends")
    rx_frequency_ghz: float = Field(..., gt=0, description="Downlink frequency of the carriers this station receives")
    station_type: Literal["VSAT", "HUB", "DEFAULT"] | None = Field(None, description="Sets the typical coupling loss; AUTO: VSAT")
    antenna_efficiency: float | None = Field(None, gt=0, le=1)
    antenna_gain_dbi: float | None = Field(None, description="Fixed gain instead of diameter and efficiency, dBi")
    coupling_loss_db: float | None = Field(None, ge=0)
    pointing_error_deg: float | None = Field(None, ge=0)
    mispoint_loss_db: float | None = Field(None, ge=0)
    other_losses_db: float | None = None
    polarization: Literal["horizontal", "vertical", "circular"] | None = None
    polarization_tilt_deg: float | None = Field(None, ge=0, le=90)
    # transmit chain
    hpa_power_w: float | None = Field(None, gt=0, description="HPA power of the station, W; omit to size it (minimal power)")
    max_hpa_power_w: float | None = Field(
        None,
        gt=0,
        description=(
            "Limit of the BUC / HPA power of the station, W. It steers only the CHOICE (the ModCods and the rates the program finds are the "
            "ones this station can send), not the calculation: what is given (a ModCod, a power) is calculated as it is and a warning says "
            "when the limit is exceeded"
        ),
    )
    hpa_c_over_imo_dbhz: float | None = None
    hpa_type: Literal["TWTA", "SSPA"] | None = None
    hpa_output_backoff_db: float | None = Field(None, ge=0)
    power_control_db: float | None = Field(None, ge=0)
    carriers_per_hpa: int | None = Field(None, ge=1)
    tx_interference: InterferenceDensityParams | None = None
    # receive chain
    antenna_noise_temperature_k: float | None = Field(None, gt=0)
    lnb_noise_figure_db: float | None = Field(None, ge=0)
    lnb_temperature_k: float | None = Field(None, ge=0)
    mean_radiating_temperature_k: float | None = Field(None, gt=0)
    rx_interference: InterferenceDensityParams | None = None

    @model_validator(mode="after")
    def _one_lnb_description(self) -> "NetworkStationParams":
        if self.lnb_noise_figure_db is not None and self.lnb_temperature_k is not None:
            raise ValueError("Give either lnb_noise_figure_db or lnb_temperature_k, not both")
        return self


class NetworkCarrierParams(BaseModel):
    """The carrier of one direction. ModCod AUTO (both fields empty): the program picks the most efficient balanced one."""

    modem_id: int | None = None
    standard: Literal["DVB-S2", "DVB-S2X"] = "DVB-S2"
    modulation: str | None = Field(None, description="AUTO (with fec_rate empty): the balanced ModCod of the standard or the modem")
    fec_rate: str | None = None
    information_rate_mbps: float | None = Field(None, gt=0, description="Useful bit rate, Mbit/s; required for the task `rates_given`")
    roll_off: float | None = Field(None, ge=0, le=1, description="AUTO: 0.20; DVB-S2X (and many modems) also 0.15, 0.10, 0.05")
    spacing_factor: float | None = Field(None, gt=0)
    overhead_pct: float | None = Field(None, ge=0)
    spreading_gain_db: float | None = Field(None, ge=0)
    allocation_step_mhz: float | None = Field(None, gt=0)
    required_es_n0_db: float | None = Field(None, ge=-20, le=40)
    required_eb_n0_db: float | None = Field(None, ge=-20, le=40)
    implementation_loss_db: float | None = Field(None, ge=0)
    system_margin_db: float | None = Field(None, ge=0)

    @model_validator(mode="after")
    def _modcod_both_or_none(self) -> "NetworkCarrierParams":
        if (self.modulation is None) != (self.fec_rate is None):
            raise ValueError("Give modulation and fec_rate together, or neither of them (AUTO)")
        return self


class NetworkLinkParams(BaseModel):
    """One direction: the carrier sent by `source` and received by `destination`."""

    source: str = Field(..., description="Name of the transmitting station")
    destination: str = Field(..., description="Name of the receiving station")
    carrier: NetworkCarrierParams
    availability_pct: float | None = Field(
        None, ge=95, le=99.99, description="Overall availability of this direction; omitted: the one of the network"
    )
    weight: float = Field(1.0, gt=0, description="Task `fill_transponder`: relative share of this direction in the information rate")


class NetworkRequest(BaseModel):
    topology: Topology = "point_to_point"
    task: Task = Field(
        "rates_given",
        description=(
            "rates_given: the rates are given, the program finds the ModCods, powers and the operating point that use the transponder "
            "in balance. fill_transponder: the transponder is given, the program finds the highest rates (in the ratio of the weights)"
        ),
    )
    satellite: SatelliteBudgetParams
    free_bandwidth_mhz: float | None = Field(
        None,
        gt=0,
        description=(
            "The part of the transponder the network may use: the free band, MHz (omitted: the whole transponder). The network is entitled to "
            "the same share of the output power (its PEB budget in MHz equals the free band): the carriers have to fit both, and both may be "
            "used up by the carriers of the two directions together (one may take more band, the other more power)"
        ),
    )
    stations: list[NetworkStationParams] = Field(..., min_length=2, max_length=2)
    links: list[NetworkLinkParams] = Field(..., min_length=1, max_length=2)
    availability: AvailabilityParams = Field(default_factory=AvailabilityParams)
    adjacent_satellites: list[AdjacentSatelliteParams] = Field(default_factory=list)
    antenna_pattern: Literal["ITU-R S.580-6", "ITU-R S.465-6"] | None = None
    frequency_reuse: FrequencyReuseParams | None = None
    rainfall_map: Literal["ITU-R P.837-7", "ITU-R P.837-6"] = "ITU-R P.837-7"

    @model_validator(mode="after")
    def _consistent(self) -> "NetworkRequest":
        if self.free_bandwidth_mhz is not None and self.free_bandwidth_mhz > self.satellite.transponder.bandwidth_mhz:
            raise ValueError("The free band cannot be wider than the transponder")
        names = [s.name for s in self.stations]
        if len(set(names)) != len(names):
            raise ValueError("Station names must be unique")
        for link in self.links:
            for end in (link.source, link.destination):
                if end not in names:
                    raise ValueError(f"The link {link.source} → {link.destination} names a station that does not exist: '{end}'")
            if link.source == link.destination:
                raise ValueError("A link needs two different stations")
        pairs = [(link.source, link.destination) for link in self.links]
        if len(set(pairs)) != len(pairs):
            raise ValueError("Two links with the same direction")
        for link in self.links:
            overall = link.availability_pct if link.availability_pct is not None else self.availability.overall_pct
            if overall is None:
                raise ValueError("Give the availability of the network or of every direction")
            if self.task == "rates_given" and link.carrier.information_rate_mbps is None:
                raise ValueError(f"The direction {link.source} → {link.destination} needs an information rate (task rates_given)")
        return self


# --- response ----------------------------------------------------------------------------


class NetworkRow(BaseModel):
    """One direction of the summary table (the rows of a SatMaster report, one carrier per row)."""

    direction: str = Field(description="'A → B'")
    source: str
    destination: str
    antennas_m: str = Field(description="Transmit → receive antenna diameters, m, e.g. '1.2 → 0.9'")
    overall_availability_pct: float
    hpa_power_w: float = Field(description="HPA (BUC) power of the transmitting station")
    hpa_limit_w: float | None = Field(None, description="The BUC power limit of the transmitting station, if it has one")
    effective_sfd_dbw_m2: float
    allocated_bandwidth_mhz: float
    peb_mhz: float = Field(description="Power equivalent bandwidth: the share of the transponder power the carrier takes, in MHz")
    information_rate_mbps: float
    standard: str = Field(description="DVB-S2 or DVB-S2X (S2X includes all the ModCods of DVB-S2)")
    modcod: str
    roll_off: float
    link_efficiency_bps_hz: float
    margin_db: float = Field(description="Worst excess margin of the two rain situations")
    link_works: bool


class TransponderTotals(BaseModel):
    carriers: int
    bandwidth_mhz: float = Field(description="Bandwidth of the transponder")
    free_bandwidth_mhz: float = Field(description="The part of it the network may use (its band and its PEB budget, MHz)")
    used_bandwidth_mhz: float
    used_bandwidth_pct: float = Field(description="Of the free band")
    used_peb_mhz: float
    used_peb_pct: float = Field(description="Of the free band: the PEB budget equals the free band in MHz")
    limited_by: Literal["Bandwidth", "Power", "Balanced", "BUC"] = Field(
        description="What limits the network: the band, the PEB (power of the transponder), both (balanced) or the BUC power limit of a station"
    )
    ibo_db: float
    obo_db: float
    c_over_im_db: float | None = Field(description="Intermodulation of the transponder at the operating point; null for a lone carrier")
    operating_point: Literal["balanced", "spare_power", "power_limited", "given"] = Field(
        description=(
            "balanced: the carriers take all the output power of the transponder at this back-off; spare_power: they need less even at the "
            "deepest back-off the program plans (bandwidth is the limit); power_limited: they need more even at the highest drive; given: typed"
        )
    )


class StationBuc(BaseModel):
    """The BUC (HPA) a station needs: the largest power of the carriers it sends."""

    station: str
    antenna_diameter_m: float
    carriers: int = Field(description="How many carriers the station sends")
    power_w: float
    limit_w: float | None = Field(None, description="The BUC limit of the station, if it has one")
    share_of_limit_pct: float | None = Field(None, description="Power as a share of the limit")


class BucSummary(BaseModel):
    """The result of the choice of the BUC: what every station needs and the largest BUC of the network."""

    stations: list[StationBuc]
    max_power_w: float = Field(description="The largest BUC power in the network")
    max_station: str = Field(description="The station that needs it")


class NetworkResponse(BaseModel):
    topology: Topology
    task: Task
    rows: list[NetworkRow]
    transponder: TransponderTotals
    buc: BucSummary
    links: list[BudgetResponse] = Field(description="The full budget of every carrier, in the order of the rows")
    notes: list[str] = Field(default_factory=list, description="What the program decided (ModCods, operating point, scaling of the rates)")
    validity: list[ValidityNoteDto] = Field(default_factory=list)
    network_works: bool = Field(description="Every direction closes and the carriers fit into the transponder")
