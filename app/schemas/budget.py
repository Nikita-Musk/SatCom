"""
API schemas of the end-to-end carrier budget (the SatMaster-style report).

Required: the places and frequencies of both stations, their antenna diameters, the satellite
longitude, SFD, G/T and saturation EIRP of the transponder, its bandwidth, the ModCod and the rate
of the carrier, and the availability. Every other input is optional: when omitted (null) the program
chooses it (a typical value, an ITU-R map, or a calculation) and lists the choice in `assumptions`.
"""
from typing import Literal

from pydantic import BaseModel, Field, model_validator


# --- request -----------------------------------------------------------------------------


class StationSiteParams(BaseModel):
    latitude_deg: float = Field(..., ge=-90, le=90)
    longitude_deg: float = Field(..., ge=-180, le=180)
    altitude_m: float | None = Field(None, ge=0, description="Height above sea level, m; AUTO: ITU-R P.1511 map")
    frequency_ghz: float = Field(..., gt=0)
    polarization: Literal["horizontal", "vertical", "circular"] | None = Field(
        None,
        description=(
            "Polarization of the satellite signal as SatMaster names it. For a linear one the tilt seen at the station "
            "is rotated by the polarization skew (it depends on the station place and the satellite longitude) and goes "
            "into the rain model; AUTO: circular"
        ),
    )
    polarization_tilt_deg: float | None = Field(
        None,
        ge=0,
        le=90,
        description=(
            "Tilt at the station against horizontal as in ITU-R P.838: 0 horizontal, 90 vertical, 45 circular; "
            "replaces `polarization` (no skew is added)"
        ),
    )
    antenna_diameter_m: float = Field(..., gt=0)
    station_type: Literal["VSAT", "HUB", "DEFAULT"] | None = Field(
        None, description="VSAT, HUB or DEFAULT: sets the typical coupling loss (0.3 / 1.0 / 0.5 dB); AUTO: VSAT"
    )
    antenna_efficiency: float | None = Field(
        None, gt=0, le=1, description="AUTO: from the methodology's antenna gain table (C 0.65/0.70, Ku 0.60/0.65 transmit/receive)"
    )
    antenna_gain_dbi: float | None = Field(None, description="Fixed gain instead of diameter and efficiency, dBi")
    coupling_loss_db: float | None = Field(
        None, ge=0, description="Waveguide / coupling loss, dB; AUTO: 0.3 for a VSAT, 1.0 for a HUB, 0.5 for a DEFAULT station"
    )
    pointing_error_deg: float | None = Field(
        None, ge=0, description="Pointing error of the antenna, degrees; the mispointing loss follows from it. Ignored when mispoint_loss_db is given"
    )
    mispoint_loss_db: float | None = Field(
        None, ge=0, description="AUTO: the methodology's table by diameter, band and direction (C and Ku), else 12·(error/beamwidth)²"
    )
    other_losses_db: float | None = Field(None, description="Other path losses; site diversity gain is negative; AUTO: 0")


class InterferenceDensityParams(BaseModel):
    """
    Csat/Io at saturation, dB·Hz. Each kind is optional: an omitted adjacent-channel or co-channel (cross-polar)
    density is the typical value of the methodology (142; 106 in Ku-band, 96 in C-band); an omitted adjacent-satellite
    density is not accounted for (it comes from the listed neighbours). `none` switches the typical values off.
    """

    adjacent_channel_dbhz: float | None = None
    adjacent_satellite_dbhz: float | None = None
    co_channel_dbhz: float | None = None
    none: bool = Field(False, description="Do not account for adjacent-channel and co-channel interference at all")


class AdjacentSatelliteParams(BaseModel):
    """A neighbouring GEO satellite network that interferes through the sidelobes of the station antennas."""

    longitude_deg: float = Field(..., ge=-180, le=180)
    name: str | None = Field(None, max_length=100, description="AUTO: the slot, e.g. 49.0°E")
    power_offset_db: float | None = Field(
        None, description="How much stronger the neighbour's saturated carrier is than the wanted one, dB; AUTO: 0 (same class)"
    )
    bandwidth_mhz: float | None = Field(None, gt=0, description="AUTO: the bandwidth of the wanted transponder")
    center_offset_mhz: float | None = Field(None, description="Neighbour's centre frequency minus ours; AUTO: 0")
    orthogonal_polarization: bool | None = Field(
        None, description="The neighbour uses the opposite polarization (cross-polar pattern S.731-1); AUTO: false"
    )


class FrequencyReuseParams(BaseModel):
    """The wanted satellite reuses the frequencies on the opposite polarization (cross-polar interference)."""

    station_xpd_db: float | None = Field(None, gt=0, description="Cross-polar isolation of the station antenna, dB; AUTO: 30")
    satellite_xpd_db: float | None = Field(None, gt=0, description="Cross-polar isolation of the satellite antenna, dB; AUTO: 30")


class UplinkParams(BaseModel):
    site: StationSiteParams
    interference: InterferenceDensityParams | None = Field(
        None,
        description=(
            "AUTO: adjacent channel and co-channel from the methodology; adjacent satellites from two typical neighbours "
            "at ±2° (calculated from the antenna pattern) when none are listed"
        ),
    )
    hpa_c_over_imo_dbhz: float | None = Field(
        None, description="Intermodulation density of the station HPA, dB·Hz; AUTO: not accounted for"
    )
    hpa_type: Literal["TWTA", "SSPA"] | None = Field(
        None, description="Amplifier technology (its back-off characteristic); AUTO: SSPA (a BUC)"
    )
    hpa_output_backoff_db: float | None = Field(
        None, ge=0, description="HPA output back-off; follows the ModCod and the amplifier type if omitted"
    )
    power_control_db: float | None = Field(None, ge=0, description="Power the station can add to fight an uplink fade, dB; AUTO: 0")
    carriers_per_hpa: int | None = Field(None, ge=1, description="AUTO: 1")
    eirp_dbw: float | None = Field(None, description="Carrier EIRP in clear sky; omit to size it (minimal power)")
    hpa_power_w: float | None = Field(None, gt=0, description="HPA power instead of the EIRP, W")


class DownlinkParams(BaseModel):
    site: StationSiteParams
    interference: InterferenceDensityParams | None = Field(None, description="AUTO: interference is not accounted for")
    antenna_noise_temperature_k: float | None = Field(
        None, gt=0, description="Antenna noise in clear sky, K; AUTO: sky (gases, 275 K) plus ground and spillover 90·(1 − antenna efficiency)"
    )
    lnb_noise_figure_db: float | None = Field(None, ge=0, description="AUTO (when neither is given): 1.0 dB")
    lnb_temperature_k: float | None = Field(None, ge=0)
    reference_temperature_k: float = Field(290.0, gt=0, description="T0 for the feed and LNB noise")
    mean_radiating_temperature_k: float | None = Field(
        None, gt=0, description="Mean radiating temperature of rain, K; omitted: 131.2 + 0.536 × the ITU-R P.1510 surface temperature (calibrated on SatMaster Pro reports)"
    )

    @model_validator(mode="after")
    def _one_lnb_description(self) -> "DownlinkParams":
        if self.lnb_noise_figure_db is not None and self.lnb_temperature_k is not None:
            raise ValueError("Give either lnb_noise_figure_db or lnb_temperature_k, not both")
        return self


class TransponderParams(BaseModel):
    type: Literal["TWTA", "LTWTA", "SSPA"] | None = Field(
        None,
        description="Transponder amplifier (LTWTA — TWTA with a linearizer); its characteristic links the input and output back-off; AUTO: TWTA"
    )
    sfd_reference_dbw_m2: float
    g_over_t_reference_db_k: float | None = Field(None, description="AUTO: 0")
    g_over_t_uplink_db_k: float = Field(..., description="Satellite G/T towards the uplink station, dB/K")
    attenuator_pad_db: float | None = Field(None, ge=0, description="AUTO: 0")
    eirp_saturation_dbw: float = Field(..., description="Saturation EIRP towards the downlink station, dBW")
    bandwidth_mhz: float = Field(..., gt=0)
    carriers: int | None = Field(
        None,
        ge=1,
        description=(
            "Carriers sharing the transponder; AUTO: by the allocated band (a carrier that takes at least 90 % of the "
            "transponder is alone). Above 1 the intermodulation follows the output back-off (C/IM 21 dB at 3.5 dB, "
            "+2 dB per dB) unless given"
        ),
    )
    balanced: bool | None = Field(
        None,
        description=(
            "No IBO/OBO given. AUTO (false): the fixed point of the methodology, as SatMaster does with its AUTO IBO (shared "
            "transponder OBO 3 dB with the input back-off of the amplifier characteristic, lone carrier the point of its ModCod); "
            "PEB then follows from the link. true: the operating point follows the link: the carrier's power share equals its "
            "bandwidth share (PEB = BW; a lone carrier owns all of the power), within the typical point (not deeper than "
            "OBO 6 dB) and the floor (the point of the ModCod for a lone carrier, OBO 3 dB for a shared transponder)"
        ),
    )
    ibo_total_db: float | None = Field(None, ge=0, description="Total input back-off; derived if omitted")
    obo_total_db: float | None = Field(
        None, ge=0, description="Total output back-off; derived if omitted (from the input back-off, else from the ModCod)"
    )
    c_over_im_db: float | None = Field(
        None, description="Transponder C/IM at the operating point, dB; omit for a single carrier (no intermodulation)"
    )
    c_over_im_for_lone_carrier: bool | None = Field(
        None,
        description=(
            "AUTO: true — as SatMaster: the C/IM of the amplifier law (type, input back-off, band) is applied to a lone carrier "
            "too (its own distortion), unless a C/IM is typed. false — the program's refinement: a lone carrier has no "
            "intermodulation, its own non-linearity is the ModCod limit of the back-off (EBU measurements)"
        ),
    )
    c_over_im_falls_with_fade: bool | None = Field(
        None,
        description=(
            "AUTO: false — the C/IM stays constant in uplink rain, as in SatMaster (right when all carriers of the transponder fade "
            "together). true — it falls with the fade of the carrier (the other carriers do not fade, the intermodulation noise stays), "
            "the conservative reading of ETSI TR 102 376-1"
        ),
    )


class SatelliteBudgetParams(BaseModel):
    longitude_deg: float = Field(..., ge=-180, le=180)
    transponder: TransponderParams


class CarrierParams(BaseModel):
    modem_id: int | None = None
    standard: Literal["DVB-S2", "DVB-S2X"] = Field(
        ..., description="ModCod table when no modem is chosen (required). DVB-S2X adds 39 ModCods and the roll-offs 0.15, 0.10, 0.05"
    )
    modulation: str
    fec_rate: str
    information_rate_mbps: float | None = Field(None, gt=0, description="Useful bit rate, Mbit/s")
    symbol_rate_msps: float | None = Field(None, gt=0, description="Symbol rate, Msym/s")
    occupied_bandwidth_mhz: float | None = Field(None, gt=0, description="Occupied bandwidth (symbol rate · (1 + roll-off)), MHz")
    overhead_pct: float | None = Field(None, ge=0, description="AUTO: 0")
    spreading_gain_db: float | None = Field(None, ge=0, description="AUTO: 0")
    roll_off: float | None = Field(None, ge=0, le=1, description="AUTO: 0.20")
    spacing_factor: float | None = Field(None, gt=0, description="Carrier spacing factor; AUTO: 1 + roll-off")
    allocation_step_mhz: float | None = Field(None, gt=0, description="AUTO: 0.01")
    required_es_n0_db: float | None = Field(
        None,
        ge=-20,
        le=40,
        description=(
            "Required Es/N0 of the demodulator, dB: the threshold of the equipment instead of the ideal one of the chosen "
            "ModCod (which still gives the spectral efficiency). AUTO: from the ModCod (standard or modem). Not together "
            "with required_eb_n0_db"
        ),
    )
    required_eb_n0_db: float | None = Field(
        None,
        ge=-20,
        le=40,
        description=(
            "Required Eb/N0 of the demodulator, dB (per information bit): Es/N0 = Eb/N0 + 10·log10(spectral efficiency of the "
            "chosen ModCod, ETSI EN 302 307-1 Table 13 note). AUTO: from the ModCod. Not together with required_es_n0_db"
        ),
    )
    implementation_loss_db: float | None = Field(None, ge=0, description="AUTO: 0 (ideal demodulator)")
    system_margin_db: float | None = Field(None, ge=0, description="AUTO: 1.0 dB (typical 0.5-1.5)")
    pilots: bool | None = Field(
        None,
        description=(
            "DVB-S2 pilots: 36 symbols after every 16 slots lower the spectral efficiency (8PSK 3/4: 2.2281 → 2.1775 bit/symbol, "
            "FEC code rate 0.7258 as SatMaster prints it), the threshold stays. AUTO: no pilots (the ETSI table). Not for a modem"
        ),
    )
    carrier_in_carrier: bool = Field(
        False,
        description=(
            "Carrier-in-carrier (DoubleTalk, CDM-760): own carrier looped back through a non-processing satellite interferes "
            "with the wanted one; residual degradation Δ(r) = Δ0(modulation) + 0.03·max(0, r) dB is added to required Es/N0 "
            "(Δ0 of CDM-760 for the modulation of the carrier, modem or standard). Outside r ±7 dB, symbol rate ratio > 3:1 "
            "or loop-back delay outside 0–300 ms the result gets a CnC unsupported validity note (not an input error)"
        ),
    )
    cnc_other_downlink_eirp_dbw: float | None = Field(
        None,
        allow_inf_nan=False,
        description=(
            "Downlink EIRP of the foreign carrier (the other direction of the CnC pair) at the satellite output, dBW; "
            "from the partner's budget. AUTO: equal to this carrier's EIRP at the satellite (equal levels, r = 0 dB). "
            "Only used when carrier_in_carrier is true"
        ),
    )
    cnc_other_symbol_rate_msps: float | None = Field(
        None,
        gt=0,
        allow_inf_nan=False,
        description=(
            "Symbol rate of the foreign carrier, Msym/s; ratio to own symbol rate above 3:1 (in either direction) is CnC "
            "unsupported. AUTO: same as own symbol rate (ratio 1:1). Only used when carrier_in_carrier is true"
        ),
    )
    cnc_loop_delay_ms: float | None = Field(
        None,
        allow_inf_nan=False,
        description=(
            "Loop-back delay of the own carrier through the satellite, ms (CDM-760 range 0–300 ms). "
            "AUTO: from the budget geometry (uplink + downlink path). Only used when carrier_in_carrier is true"
        ),
    )


# Общая доступность, которую принимает бюджет (решение владельца: выше не поднимать)
MAX_OVERALL_PCT = 99.99


class AvailabilityParams(BaseModel):
    overall_pct: float | None = Field(
        None,
        ge=95,
        le=99.99,
        description=(
            "Overall availability of the link in an average year: a hard requirement, the result is exactly this value. "
            "AUTO (omitted): the maximal availability the given uplink power allows is found (the uplink power must be given)"
        ),
    )
    uplink_pct: float | None = Field(None, ge=95, le=99.999, description="Uplink share; found automatically if omitted")
    downlink_pct: float | None = Field(
        None,
        ge=95,
        le=99.999,
        description=(
            "Downlink share. With the uplink share and no overall value the overall is their product (as SatMaster takes the "
            "availability of each link); with the overall value the uplink share follows from it"
        ),
    )

    @model_validator(mode="after")
    def _legs(self) -> "AvailabilityParams":
        down = self.downlink_pct
        if down is None:
            return self
        up, overall = self.uplink_pct, self.overall_pct
        if overall is None:
            if up is None:
                raise ValueError("With the downlink availability give the uplink one too (or the overall availability)")
            overall = up * down / 100.0
            if overall < 95.0:
                raise ValueError(f"The overall availability {up:g} % × {down:g} % = {overall:.4f} % is below 95 %")
            if overall > MAX_OVERALL_PCT:
                # обрезать нельзя: доли перестали бы давать общую, и повторная проверка запроса (подбор, анализ) отвергла бы его
                raise ValueError(
                    f"The overall availability {up:g} % × {down:g} % = {overall:.4f} % is above {MAX_OVERALL_PCT} %, the highest the budget takes"
                )
            self.overall_pct = overall
        elif up is None:
            up = overall / down * 100.0
            if up > 99.999:
                raise ValueError(f"The overall availability {overall:g} % needs an uplink above 99.999 % with a downlink of {down:g} %")
            self.uplink_pct = up
        elif abs(up * down / 100.0 - overall) > 1e-4:
            raise ValueError(f"The overall availability {overall:g} % is not uplink {up:g} % × downlink {down:g} %; give two of the three")
        return self


SolveFor = Literal[
    "uplink_power",
    "uplink_antenna_diameter",
    "downlink_antenna_diameter",
    "information_rate",
    "availability",
]


class BudgetRequest(BaseModel):
    band: Literal["C", "Ku"] | None = Field(
        None,
        description=(
            "Optional, the UI does not send it: the band is taken from the frequency of each station (the two legs may be in different "
            "bands). The band picks the typical values (antenna gain table, mispointing table, LNB noise figure, cross-polar/co-channel "
            "density, spillover noise). When it is given, every frequency must lie in it (C 3.4–7.1 GHz, Ku 10.7–14.8 GHz)"
        ),
    )
    uplink: UplinkParams
    downlink: DownlinkParams
    satellite: SatelliteBudgetParams
    carrier: CarrierParams
    availability: AvailabilityParams
    adjacent_satellites: list[AdjacentSatelliteParams] = Field(
        default_factory=list,
        description="Neighbouring satellites: their interference is calculated from the station antenna patterns",
    )
    typical_neighbours: bool | None = Field(
        None,
        description=(
            "AUTO (false): with no listed neighbours and no typed density the adjacent-satellite Csat/ASIo is 100 dB·Hz, "
            "the typical value of SatMaster Pro. true: two typical neighbours at ±2° of the same class are assumed and "
            "their Csat/ASIo is calculated per leg from the station antenna pattern and the bandwidth"
        ),
    )
    antenna_pattern: Literal["ITU-R S.580-6", "ITU-R S.465-6"] | None = Field(
        None, description="Station antenna sidelobe envelope used for the neighbours; AUTO: ITU-R S.580-6"
    )
    frequency_reuse: FrequencyReuseParams | None = Field(
        None, description="Set when the wanted satellite reuses the frequencies on the other polarization; AUTO: no reuse"
    )
    rainfall_map: Literal["ITU-R P.837-7", "ITU-R P.837-6"] = Field(
        "ITU-R P.837-7", description="Version of the rain rate map; P.837-6 reproduces SatMaster Pro"
    )
    solve_for: SolveFor | None = Field(
        None,
        description=(
            "Find this quantity instead of calculating the margin: the minimal uplink power, the minimal "
            "antenna diameter (uplink needs hpa_power_w; downlink needs the uplink power), the maximal "
            "information rate or the maximal availability (the last two need the uplink power too)"
        ),
    )

    @model_validator(mode="after")
    def _consistent_inputs(self) -> "BudgetRequest":
        up, carrier = self.uplink, self.carrier
        if up.eirp_dbw is not None and up.hpa_power_w is not None:
            raise ValueError("Give either the uplink EIRP or the HPA power, not both")
        if carrier.required_es_n0_db is not None and carrier.required_eb_n0_db is not None:
            raise ValueError("Give either the required Es/N0 or the required Eb/N0, not both")

        rates = [carrier.information_rate_mbps, carrier.symbol_rate_msps, carrier.occupied_bandwidth_mhz]
        given = sum(r is not None for r in rates)
        if self.solve_for == "information_rate":
            if given > 1:
                raise ValueError("Give at most one of information_rate_mbps, symbol_rate_msps, occupied_bandwidth_mhz")
        elif given != 1:
            raise ValueError(
                "Give exactly one of information_rate_mbps, symbol_rate_msps, occupied_bandwidth_mhz"
            )

        has_power = up.eirp_dbw is not None or up.hpa_power_w is not None
        if self.availability.overall_pct is None:
            # AUTO: доступность — искомая величина (максимальная при заданной мощности)
            if self.solve_for not in (None, "availability"):
                raise ValueError("The availability is AUTO (the unknown); another quantity cannot be searched for at the same time")
            planned_load = self.satellite.transponder.carriers is not None  # число несущих задано: мощность даёт план загрузки
            if not has_power and not planned_load:
                raise ValueError(
                    "The availability is AUTO: give the uplink power (EIRP or HPA power) or the number of carriers "
                    "(the loading plan) to find the maximal availability"
                )
            self.solve_for = "availability"
        if self.solve_for == "uplink_antenna_diameter":
            if up.hpa_power_w is None:
                raise ValueError("To find the uplink antenna diameter give the HPA power (uplink.hpa_power_w)")
            if up.site.antenna_gain_dbi is not None:
                raise ValueError("The uplink antenna gain is fixed; remove antenna_gain_dbi to find the diameter")
        if self.solve_for == "downlink_antenna_diameter":
            if not has_power:
                raise ValueError("To find the downlink antenna diameter give the uplink power (EIRP or HPA power)")
            if self.downlink.site.antenna_gain_dbi is not None:
                raise ValueError("The downlink antenna gain is fixed; remove antenna_gain_dbi to find the diameter")
        if self.solve_for in ("information_rate", "availability") and not has_power:
            if not (self.solve_for == "availability" and self.availability.overall_pct is None and self.satellite.transponder.carriers is not None):
                raise ValueError("Give the uplink power (EIRP or HPA power): it is fixed while this quantity is found")
        return self


# --- response ----------------------------------------------------------------------------


class AttenuationResult(BaseModel):
    gaseous_db: float
    scintillation_db: float
    cloud_db: float
    rain_db: float
    total_db: float


class InterferenceResult(BaseModel):
    """C/I of each kind in dB; null where that interference is not accounted for."""

    adjacent_channel_db: float | None
    adjacent_satellite_db: float | None
    co_channel_db: float | None
    intermodulation_db: float | None
    cross_polar_db: float | None = Field(None, description="Cross-polar reuse (XPD of antennas and rain); null without reuse")


class UplinkCaseResult(BaseModel):
    eirp_dbw: float
    power_control_used_db: float
    ibo_total_db: float
    ibo_per_carrier_db: float
    mispoint_db: float
    fspl_db: float
    attenuation: AttenuationResult
    other_losses_db: float
    c_over_no_dbhz: float
    c_over_n_db: float
    interference: InterferenceResult
    c_over_ni_db: float
    eb_over_nio_db: float


class DownlinkCaseResult(BaseModel):
    eirp_saturation_dbw: float
    obo_total_db: float
    obo_per_carrier_db: float
    eirp_per_carrier_dbw: float
    mispoint_db: float
    fspl_db: float
    attenuation: AttenuationResult
    other_losses_db: float
    noise_increase_db: float
    degradation_db: float
    system_noise_k: float
    g_over_t_db_k: float
    c_over_no_dbhz: float
    c_over_n_db: float
    interference: InterferenceResult
    c_over_ni_db: float
    eb_over_nio_db: float


class EndToEndResult(BaseModel):
    c_over_no_dbhz: float
    c_over_n_db: float
    interference: InterferenceResult
    c_over_i_db: float | None
    c_over_n0io_dbhz: float
    c_over_ni_db: float
    eb_over_nio_db: float
    implementation_loss_db: float
    system_margin_db: float
    net_es_over_nio_db: float
    required_es_over_nio_db: float
    excess_margin_db: float
    cnc_level_ratio_db: float | None = None
    cnc_degradation_db: float | None = None


class EirpDensityResult(BaseModel):
    flange_transmit_dbw_hz: float
    satellite_dbw_hz: float
    flange_receive_dbw_hz: float


class CaseResultDto(BaseModel):
    name: str
    uplink: UplinkCaseResult
    downlink: DownlinkCaseResult
    end_to_end: EndToEndResult
    eirp_density: EirpDensityResult


class SaturationDto(BaseModel):
    gain_1m2_db: float
    uplink_c_over_no_dbhz: float
    downlink_c_over_no_dbhz: float
    total_c_over_no_dbhz: float
    uplink_eirp_for_saturation_dbw: float


class LegGeneralDto(BaseModel):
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
    xpd_rain_db: float | None = Field(None, description="Cross-polar discrimination in rain per ITU-R P.618; null without rain")


class StationPowerDto(BaseModel):
    eirp_per_carrier_dbw: float
    power_control_db: float
    total_eirp_dbw: float
    antenna_gain_dbi: float
    flange_power_dbw: float
    hpa_output_backoff_db: float
    waveguide_loss_db: float
    carriers_per_hpa: int
    hpa_power_dbw: float
    hpa_power_w: float


class SpaceSegmentDto(BaseModel):
    overall_availability_pct: float
    information_rate_mbps: float
    information_rate_with_overhead_mbps: float
    transmit_rate_mbps: float
    symbol_rate_msps: float
    noise_bandwidth_dbhz: float
    occupied_bandwidth_mhz: float
    minimum_allocated_bandwidth_mhz: float
    allocated_bandwidth_mhz: float
    link_efficiency_bps_hz: float
    bandwidth_used_pct: float
    used_power_dbw: float
    power_used_pct: float
    max_carriers: float
    limited_by: str
    power_equivalent_bandwidth_mhz: float
    fits_transponder: bool = Field(
        True, description="False: the carrier needs more bandwidth or more power than the transponder has, the link is impossible"
    )


class DerivedInputsDto(BaseModel):
    """Values the program derives from the inputs (the AUTO fields of the report)."""

    effective_sfd_dbw_m2: float
    transponder_ibo_db: float
    transponder_obo_db: float
    transponder_backoff_source: Literal["input", "curve", "modcod", "balanced", "spare_power", "power_limited", "typical"]
    hpa_ibo_db: float
    hpa_obo_db: float
    hpa_backoff_source: Literal["input", "curve", "modcod", "balanced", "spare_power", "power_limited", "typical"]
    antenna_noise_k: float  # шум антенны downlink в ясную погоду (введённый или рассчитанный)
    spectral_efficiency: float
    fec_rate_effective: float
    required_es_n0_db: float
    required_eb_n0_db: float
    uplink_availability_pct: float
    downlink_availability_pct: float
    band: str | None = Field(None, description="Band whose typical values were used: the chosen one, else by the frequencies")


class SolutionDto(BaseModel):
    """
    What was found when `solve_for` is used.

    status: solved — the value is the exact limit; at_limit — the search range ended before the limit
    was reached (e.g. the carrier already fills the transponder); not_reachable — even the best value
    in the range leaves the link short of the requirement.
    """

    target: SolveFor
    unit: str
    value: float
    status: Literal["solved", "at_limit", "not_reachable"]
    margin_db: float = Field(description="Worst excess margin of the two rain situations at `value`")
    range_low: float | None = Field(None, description="Lower end of the searched range")
    range_high: float | None = Field(None, description="Upper end of the searched range")


class AssumptionDto(BaseModel):
    """An input the user left empty and what the program used instead."""

    key: str = Field(description="Path of the input, e.g. uplink.coupling_loss_db")
    value: float | str | None
    unit: str
    source: Literal["typical", "itu_map", "computed", "not_accounted"] = Field(
        description="typical value; ITU-R map; calculated from other inputs; or the effect is left out"
    )


class AdjacentLegDto(BaseModel):
    visible: bool = Field(description="False: the neighbour is below the station's horizon, no interference")
    separation_deg: float
    discrimination_db: float | None = Field(description="Antenna gain on the axis minus gain towards the neighbour")
    overlap_pct: float
    csat_over_asio_dbhz: float | None


class AdjacentSatelliteResult(BaseModel):
    name: str
    longitude_deg: float
    pattern: str
    orthogonal_polarization: bool
    nominal: bool = Field(False, description="A typical neighbour at the standard orbital spacing (none were listed), not a real satellite")
    uplink: AdjacentLegDto
    downlink: AdjacentLegDto


class ValidityNoteDto(BaseModel):
    code: str = Field(description="What the note is about, e.g. downlink.frequency, transponder.curve")
    severity: Literal["info", "warning"] = Field(description="warning: the result leaves the range checked against SatMaster Pro; info: an assumption to know")
    message: str


class BudgetResponse(BaseModel):
    mode: Literal["sized", "eirp", "hpa_power"]
    solution: SolutionDto | None = None
    assumptions: list[AssumptionDto] = Field(default_factory=list)
    derived: DerivedInputsDto
    saturation: SaturationDto
    uplink_general: LegGeneralDto
    downlink_general: LegGeneralDto
    cases: list[CaseResultDto]
    station_power: StationPowerDto
    space_segment: SpaceSegmentDto
    adjacent_satellites: list[AdjacentSatelliteResult] = Field(default_factory=list)
    validity: list[ValidityNoteDto] = Field(
        default_factory=list, description="Limits of the result: what is assumed or extrapolated beyond the range checked against SatMaster Pro"
    )
    link_works: bool = Field(description="Excess margin is non-negative in both rain situations and the carrier fits into the transponder")
