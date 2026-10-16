"""
The links of a network as ordinary single-carrier budgets.

A network is a set of carriers that share a transponder. Every direction (station → station) is one `BudgetRequest` of the
verified single-carrier engine: the uplink side is the transmit chain of the source station, the downlink side the receive chain of
the destination; the transponder point (number of carriers, back-off) is the one the network layer decided.
"""
from app.schemas.budget import (
    AvailabilityParams,
    BudgetRequest,
    CarrierParams,
    DownlinkParams,
    SatelliteBudgetParams,
    StationSiteParams,
    TransponderParams,
    UplinkParams,
)
from app.schemas.network import NetworkCarrierParams, NetworkLinkParams, NetworkRequest, NetworkStationParams


def station_named(request: NetworkRequest, name: str) -> NetworkStationParams:
    return next(s for s in request.stations if s.name == name)


def _site(station: NetworkStationParams, frequency_ghz: float) -> StationSiteParams:
    return StationSiteParams(
        latitude_deg=station.latitude_deg,
        longitude_deg=station.longitude_deg,
        altitude_m=station.altitude_m,
        frequency_ghz=frequency_ghz,
        polarization=station.polarization,
        polarization_tilt_deg=station.polarization_tilt_deg,
        antenna_diameter_m=station.antenna_diameter_m,
        station_type=station.station_type,
        antenna_efficiency=station.antenna_efficiency,
        antenna_gain_dbi=station.antenna_gain_dbi,
        coupling_loss_db=station.coupling_loss_db,
        pointing_error_deg=station.pointing_error_deg,
        mispoint_loss_db=station.mispoint_loss_db,
        other_losses_db=station.other_losses_db,
    )


def _carrier(carrier: NetworkCarrierParams, modcod: tuple[str, str], information_rate_mbps: float | None) -> CarrierParams:
    return CarrierParams(
        modem_id=carrier.modem_id,
        standard=carrier.standard,
        modulation=modcod[0],
        fec_rate=modcod[1],
        information_rate_mbps=information_rate_mbps,
        roll_off=carrier.roll_off,
        spacing_factor=carrier.spacing_factor,
        overhead_pct=carrier.overhead_pct,
        spreading_gain_db=carrier.spreading_gain_db,
        allocation_step_mhz=carrier.allocation_step_mhz,
        required_es_n0_db=carrier.required_es_n0_db,
        required_eb_n0_db=carrier.required_eb_n0_db,
        implementation_loss_db=carrier.implementation_loss_db,
        system_margin_db=carrier.system_margin_db,
    )


def link_request(
    network: NetworkRequest,
    link: NetworkLinkParams,
    modcod: tuple[str, str],
    transponder: TransponderParams,
    information_rate_mbps: float | None = None,
) -> BudgetRequest:
    """The budget of one direction with the given ModCod, rate and transponder point."""
    source, destination = station_named(network, link.source), station_named(network, link.destination)
    rate = information_rate_mbps if information_rate_mbps is not None else link.carrier.information_rate_mbps
    overall = link.availability_pct if link.availability_pct is not None else network.availability.overall_pct
    return BudgetRequest(
        uplink=UplinkParams(
            site=_site(source, source.tx_frequency_ghz),
            interference=source.tx_interference,
            hpa_c_over_imo_dbhz=source.hpa_c_over_imo_dbhz,
            hpa_type=source.hpa_type,
            hpa_output_backoff_db=source.hpa_output_backoff_db,
            power_control_db=source.power_control_db,
            carriers_per_hpa=source.carriers_per_hpa,
            hpa_power_w=source.hpa_power_w,
        ),
        downlink=DownlinkParams(
            site=_site(destination, destination.rx_frequency_ghz),
            interference=destination.rx_interference,
            antenna_noise_temperature_k=destination.antenna_noise_temperature_k,
            lnb_noise_figure_db=destination.lnb_noise_figure_db,
            lnb_temperature_k=destination.lnb_temperature_k,
            mean_radiating_temperature_k=destination.mean_radiating_temperature_k,
        ),
        satellite=SatelliteBudgetParams(longitude_deg=network.satellite.longitude_deg, transponder=transponder),
        carrier=_carrier(link.carrier, modcod, rate),
        availability=AvailabilityParams(overall_pct=overall, uplink_pct=network.availability.uplink_pct),
        adjacent_satellites=network.adjacent_satellites,
        antenna_pattern=network.antenna_pattern,
        frequency_reuse=network.frequency_reuse,
        rainfall_map=network.rainfall_map,
    )


def shared_transponder(network: NetworkRequest, carriers: int, obo_db: float | None) -> TransponderParams:
    """The transponder with the number of carriers of the network and the back-off the network layer chose (typed values win)."""
    transponder = network.satellite.transponder.model_copy(deep=True)
    transponder.carriers = carriers
    if obo_db is not None and transponder.obo_total_db is None and transponder.ibo_total_db is None:
        transponder.obo_total_db = obo_db
    return transponder
