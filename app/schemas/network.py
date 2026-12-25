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

Topology = Literal["point_to_point", "star", "cnc", "mesh"]
Task = Literal["rates_given", "fill_transponder"]
OutboundMode = Literal["CCM", "ACM"]
MeshMode = Literal["one_hop", "via_hub"]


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
    symbol_rate_msps: float | None = Field(None, gt=0, description="Symbol rate, Msym/s; star outbound, especially ACM")
    occupied_bandwidth_mhz: float | None = Field(None, gt=0, description="Occupied bandwidth, MHz; alternative to the symbol rate")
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
        rates = [self.information_rate_mbps, self.symbol_rate_msps, self.occupied_bandwidth_mhz]
        if sum(rate is not None for rate in rates) > 1:
            raise ValueError("Give at most one of information_rate_mbps, symbol_rate_msps, occupied_bandwidth_mhz")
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
    mode: OutboundMode = Field("CCM", description="Star outbound: constant ModCod (CCM) or adaptive per remote (ACM)")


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
    hub: str | None = Field(None, description="Name of the HUB station; required for the star topology and for the mesh via the HUB")
    mesh_mode: MeshMode = Field(
        "one_hop",
        description=(
            "The mesh topology only. one_hop: every remote i → remote j pair is a direct budget. via_hub: every pair is relayed by the "
            "HUB as two independent hops (remote → HUB, HUB → remote): the noise does not accumulate, the pair margin is the worst "
            "of the hops, the availability is their product, the delay is the sum of the earth–satellite paths"
        ),
    )
    free_bandwidth_mhz: float | None = Field(
        None,
        gt=0,
        description=(
            "The part of the transponder the network may use: the free band, MHz (omitted: the whole transponder). The network is entitled to "
            "the same share of the output power (its PEB budget in MHz equals the free band): the carriers have to fit both, and both may be "
            "used up by the carriers of the two directions together (one may take more band, the other more power)"
        ),
    )
    stations: list[NetworkStationParams] = Field(..., min_length=2, max_length=33)
    links: list[NetworkLinkParams] = Field(..., min_length=1, max_length=33)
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
        if self.topology == "point_to_point" and (len(self.stations) != 2 or len(self.links) > 2):
            raise ValueError("A point-to-point network has two stations and at most two directions")
        for link in self.links:
            for end in (link.source, link.destination):
                broadcast = self.topology == "star" and link.destination == "*" and end == "*"
                if not broadcast and end not in names:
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
            acm_outbound = self.topology == "star" and link.destination == "*" and link.mode == "ACM"
            if self.task == "rates_given" and link.carrier.information_rate_mbps is None and not acm_outbound:
                raise ValueError(f"The direction {link.source} → {link.destination} needs an information rate (task rates_given)")
        return self

    @model_validator(mode="after")
    def _consistent_star(self) -> "NetworkRequest":
        if self.topology != "star":
            if self.hub is not None and not (self.topology == "mesh" and self.mesh_mode == "via_hub"):
                raise ValueError("The hub is used only by the star topology and by the mesh via the HUB")
            return self
        if self.hub is None or self.hub not in {station.name for station in self.stations}:
            raise ValueError("The star topology needs the name of an existing hub station")
        if self.task == "fill_transponder":
            raise ValueError("The task fill_transponder is not available for the star topology yet")
        outbound = [link for link in self.links if link.source == self.hub and link.destination == "*"]
        if len(outbound) != 1:
            raise ValueError("The star needs exactly one outbound link: hub → *")
        for link in self.links:
            if link is outbound[0]:
                continue
            if link.destination != self.hub or link.source == self.hub:
                raise ValueError("In a star every inbound link goes remote → hub; remote-to-remote links are not allowed")
            if link.mode != "CCM":
                raise ValueError("ACM is available only for the star outbound")
            if link.carrier.symbol_rate_msps is not None or link.carrier.occupied_bandwidth_mhz is not None:
                raise ValueError("Symbol rate and occupied bandwidth are available only for the star outbound")
        carrier = outbound[0].carrier
        if outbound[0].mode == "ACM" and carrier.symbol_rate_msps is None and carrier.occupied_bandwidth_mhz is None:
            raise ValueError("The ACM outbound needs a symbol rate or an occupied bandwidth")
        return self

    @model_validator(mode="after")
    def _consistent_cnc(self) -> "NetworkRequest":
        if self.topology != "cnc":
            return self
        if len(self.stations) != 2:
            raise ValueError("The CnC topology is a pair: exactly two stations")
        if not 1 <= len(self.links) <= 2:
            raise ValueError("The CnC topology needs one or two directions")
        if self.task == "fill_transponder":
            raise ValueError("The task fill_transponder is not available for the CnC topology yet")
        if any(link.mode != "CCM" for link in self.links):
            raise ValueError("ACM is available only for the star outbound")
        if len(self.links) == 2:
            first, second = self.links
            if first.source != second.destination or first.destination != second.source:
                raise ValueError("The CnC pair is the two opposite directions A → B and B → A")
        one, other = self.stations
        if one.tx_frequency_ghz != other.tx_frequency_ghz or one.rx_frequency_ghz != other.rx_frequency_ghz:
            raise ValueError("The CnC pair works on ONE frequency: both stations need the same tx and the same rx frequency")
        return self

    @model_validator(mode="after")
    def _consistent_mesh(self) -> "NetworkRequest":
        if self.topology != "mesh":
            if self.mesh_mode != "one_hop":
                raise ValueError("mesh_mode is used only by the mesh topology")
            return self
        if any(link.mode != "CCM" for link in self.links):
            raise ValueError("ACM is available only for the star outbound")
        if self.mesh_mode == "one_hop":
            if self.hub is not None:
                raise ValueError("The one-hop mesh has no HUB; the hub is the relay of the via_hub mode")
            return self
        if self.hub is None or self.hub not in {station.name for station in self.stations}:
            raise ValueError("The mesh via the HUB needs the name of an existing hub station")
        if self.task == "fill_transponder":
            raise ValueError("The task fill_transponder is not available for the mesh via the HUB yet")
        for link in self.links:
            if link.source == self.hub or link.destination == self.hub:
                raise ValueError("In the mesh via the HUB the links are the remote → remote pairs; the HUB is the relay, given by `hub`")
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


class StarAcmRow(BaseModel):
    """ModCod choices of one remote on the shared ACM outbound."""

    station: str
    peak_modcod: str
    guaranteed_modcod: str
    peak_efficiency_bps_hz: float
    guaranteed_efficiency_bps_hz: float
    clear_cni_db: float = Field(description="Available net Es/(N0+I0) in clear sky, dB")
    availability_cni_db: float = Field(description="Available net Es/(N0+I0) in the worst rain case, dB")


class StarAcm(BaseModel):
    rows: list[StarAcmRow]
    throughput_mbps: float = Field(description="Symbol rate times the mean guaranteed spectral efficiency of the remotes")
    symbol_rate_msps: float


class CncDirection(BaseModel):
    """One direction of the CnC pair: the level ratio, the degradation (the price) and the margins with and without CnC."""

    direction: str
    level_ratio_db: float = Field(description="r = foreign carrier level − own loop-back level at the demodulator input (clear sky), dB")
    degradation_db: float = Field(description="Δ(r) of CDM-760 added to the required Es/N0 (clear sky), dB")
    margin_db: float = Field(description="Worst excess margin of the two rain situations with CnC, dB")
    margin_plain_db: float = Field(description="Worst margin of the same carrier without CnC (a plain duplex direction), dB")


class CncSummary(BaseModel):
    """The CnC pair against the plain duplex: the same two carriers without CnC, in parallel."""

    directions: list[CncDirection]
    duplex_bandwidth_mhz: float = Field(description="Allocated bandwidth of the pair without CnC: the two carriers add up")
    cnc_bandwidth_mhz: float = Field(description="The pair on ONE frequency: the transponder band counts once (the wider of the two carriers)")
    bandwidth_saving_mhz: float
    bandwidth_saving_pct: float = Field(description="Of the duplex bandwidth")


class MeshPair(BaseModel):
    """One communicating pair of the mesh: the worst of its hops, their combined availability and delay."""

    source: str
    destination: str
    direction: str = Field(description="'A → B' (the hops show the way through the HUB)")
    hops: list[str] = Field(description="The budgeted directions of the pair, e.g. ['A → HUB', 'HUB → B'] for the via_hub mode")
    margin_db: float = Field(description="The worst excess margin of the hops, dB")
    availability_pct: float = Field(description="The product of the hop availabilities, %")
    delay_ms: float = Field(description="The sum of the earth–satellite paths of the hops (the real geometry), ms")
    information_rate_mbps: float = Field(description="The smaller information rate of the hops")
    link_works: bool = Field(description="Every hop of the pair closes")


class MeshSummary(BaseModel):
    """The mesh: one entry per communicating pair, the worst pair and the number of simultaneous carriers."""

    mode: MeshMode
    pairs: list[MeshPair]
    worst_pair: str = Field(description="The direction of the pair with the least margin")
    simultaneous_carriers: int = Field(description="K: the carriers the loading of the transponder is counted with")


class NetworkResponse(BaseModel):
    topology: Topology
    task: Task
    rows: list[NetworkRow]
    transponder: TransponderTotals
    buc: BucSummary
    links: list[BudgetResponse] = Field(description="The full budget of every carrier, in the order of the rows")
    acm: StarAcm | None = Field(None, description="Per-remote ModCods and throughput of the star ACM outbound")
    cnc: CncSummary | None = Field(None, description="The CnC pair against the plain duplex (bandwidth saving, price, margins, level ratios)")
    mesh: MeshSummary | None = Field(None, description="The mesh: one entry per communicating pair (margin, availability, delay, rate), the worst pair")
    notes: list[str] = Field(default_factory=list, description="What the program decided (ModCods, operating point, scaling of the rates)")
    validity: list[ValidityNoteDto] = Field(default_factory=list)
    network_works: bool = Field(description="Every direction closes and the carriers fit into the transponder")
