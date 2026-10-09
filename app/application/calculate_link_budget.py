from dataclasses import dataclass

from app.domain.amplifier import Amplifier, AmplifierOperatingPoint
from app.domain.antenna import Antenna
from app.domain.antenna_pattern import AntennaPattern, ItuS465Pattern, ItuS580Pattern
from app.domain.earth_station import (
    EarthStation,
    GroundLocation,
    ReceiveChain,
    StationLosses,
    TransmitChain,
)
from app.domain.link_budget import (
    Downlink,
    LegResult,
    LinkBudget,
    LinkBudgetResult,
    Uplink,
    sky_attenuation_db,
)
from app.domain.propagation import (
    LinkGeometry,
    PathLoss,
    PropagationConditions,
    PropagationModel,
)
from app.domain.interference import (
    AdjacentSatelliteInterference,
    CrossPolarReuse,
    FixedInterference,
    InterferenceSource,
)
from app.domain.modem import Modem, ModemRepository
from app.domain.satellite import Satellite
from app.domain.units import Angle, Distance, Frequency, Power, Temperature
from app.domain.waveform import ModCod, ModCodCatalog, Waveform
from app.schemas.link_budget import (
    AmplifierResult,
    ContributionResult,
    DownlinkResult,
    GeometryResult,
    LinkBudgetRequest,
    LinkBudgetResponse,
    PathResult,
    PerformanceResult,
    ReceiveResult,
    StationLossesResult,
    TransmitResult,
    UplinkResult,
)


def _path_result(path: PathLoss) -> PathResult:
    return PathResult(
        fspl_db=round(path.fspl_db, 2),
        atmospheric_loss_db=round(path.gaseous_db, 2),
        rain_loss_db=round(path.rain_db, 2),
        cloud_loss_db=round(path.cloud_db, 2),
        scintillation_loss_db=round(path.scintillation_db, 2),
        atmospheric_total_db=round(path.atmospheric_total_db, 2),
        total_path_loss_db=round(path.total_db, 2),
    )


_PATTERNS: dict[str, AntennaPattern] = {
    "ITU-R S.580-6": ItuS580Pattern(),
    "ITU-R S.465-6": ItuS465Pattern(),
}


def _losses_result(losses: StationLosses) -> StationLossesResult:
    return StationLossesResult(
        pointing_db=round(losses.pointing_db, 3), polarization_db=round(losses.polarization_db, 3)
    )


def _amplifier_result(point: AmplifierOperatingPoint | None) -> AmplifierResult | None:
    if point is None:
        return None
    return AmplifierResult(
        type=point.kind,
        saturated_power_dbw=round(point.saturated_power.dbw, 2),
        ibo_db=round(point.ibo_db, 2),
        obo_db=round(point.obo_db, 2),
        output_power_dbw=round(point.output_power.dbw, 2),
    )


@dataclass(frozen=True)
class Calculation:
    """Domain-level outcome of one calculation, before it is rounded for the API."""

    budget: LinkBudget
    station: EarthStation
    amplifier_point: AmplifierOperatingPoint | None
    result: LinkBudgetResult


class CalculateLinkBudget:
    """
    Use case: build the domain model from an API request, run the calculation and
    map the result back. All dependencies (propagation model, ModCod catalog) are injected.
    """

    def __init__(
        self,
        propagation_model: PropagationModel,
        default_catalog: ModCodCatalog,
        modems: ModemRepository | None = None,
    ) -> None:
        self._propagation_model = propagation_model
        self._default_catalog = default_catalog
        self._modems = modems

    def modcods_for(self, modem_id: int | None) -> list[ModCod]:
        """ModCods available with the given modem (the DVB-S2 standard if None)."""
        return self._resolve_catalog(modem_id).all()

    def _resolve_catalog(self, modem_id: int | None) -> ModCodCatalog:
        """The DVB-S2 standard by default, or the ModCod table of the selected modem."""
        if modem_id is None:
            return self._default_catalog
        modem = self._modems.get(modem_id) if self._modems else None
        if modem is None:
            raise ValueError(f"Modem with id {modem_id} not found")
        return modem

    def execute(self, request: LinkBudgetRequest) -> LinkBudgetResponse:
        calculation = self.run(request)
        return self._to_response(
            request,
            calculation.budget,
            calculation.station,
            calculation.amplifier_point,
            calculation.result,
        )

    def run(self, request: LinkBudgetRequest) -> "Calculation":
        """Calculate and return the unrounded domain objects (used by the analysis tools)."""
        link = request.link_params
        catalog = self._resolve_catalog(link.modem_id)
        modcod = catalog.get(link.modulation, link.fec_rate)
        station, amplifier_point = self._build_station(request, modcod)
        satellite = self._build_satellite(request)
        waveform = Waveform(
            modcod=modcod,
            bandwidth=Frequency(link.bandwidth_hz),
            roll_off=link.roll_off_factor,
            implementation_margin_db=link.implementation_margin_db,
        )
        if isinstance(catalog, Modem):
            catalog.check_symbol_rate(waveform.symbol_rate_sps)

        budget = LinkBudget(
            uplink=Uplink(station, satellite, Frequency.from_ghz(link.uplink_frequency_ghz)),
            downlink=Downlink(station, satellite, Frequency.from_ghz(link.downlink_frequency_ghz)),
            waveform=waveform,
            conditions=PropagationConditions(
                availability_pct=request.propagation.availability_pct,
                polarization_tilt_deg=request.propagation.polarization_tilt_deg,
            ),
            propagation_model=self._propagation_model,
            geometry=self._manual_geometry(request),
            interference_sources=self._interference_sources(request),
            antenna_pattern=_PATTERNS[request.antenna_pattern],
        )
        return Calculation(budget, station, amplifier_point, budget.calculate())

    # --- DTO → domain -------------------------------------------------------------------

    @staticmethod
    def _build_station(
        request: LinkBudgetRequest, modcod: ModCod
    ) -> tuple[EarthStation, AmplifierOperatingPoint | None]:
        tx, rx, gs = request.transmit_side, request.receive_side, request.propagation.ground_station
        # С усилителем tx_power_w — насыщенная мощность, рабочая мощность меньше на OBO
        amplifier_point: AmplifierOperatingPoint | None = None
        power = Power(tx.tx_power_w)
        if tx.amplifier is not None:
            amplifier_point = Amplifier(power, tx.amplifier.type, tx.amplifier.ibo_db).operating_point(modcod)
            power = amplifier_point.output_power
        station = EarthStation(
            location=GroundLocation(gs.latitude_deg, gs.longitude_deg, Distance(gs.altitude_m)),
            transmit=TransmitChain(
                power=power,
                feed_loss_db=tx.tx_losses_db,
                antenna=Antenna(Distance(tx.antenna_diameter_m), tx.antenna_efficiency),
                pointing_error=Angle(tx.pointing_error_deg),
                polarization_error=Angle(tx.polarization_error_deg),
            ),
            receive=ReceiveChain(
                antenna=Antenna(Distance(rx.antenna_diameter_m), rx.antenna_efficiency),
                noise_figure_db=rx.noise_figure_db,
                line_loss_db=rx.line_loss_db,
                antenna_noise_temperature=Temperature(rx.antenna_noise_temp_k),
                pointing_error=Angle(rx.pointing_error_deg),
                polarization_error=Angle(rx.polarization_error_deg),
            ),
        )
        return station, amplifier_point

    @staticmethod
    def _interference_sources(request: LinkBudgetRequest) -> tuple[InterferenceSource, ...]:
        sources: list[InterferenceSource] = [
            FixedInterference(
                name=i.name,
                c_over_i_db=i.c_over_i_db,
                bandwidth=None if i.bandwidth_mhz is None else Frequency.from_mhz(i.bandwidth_mhz),
                center_offset_hz=i.center_offset_mhz * 1e6,
            )
            for i in request.interference
        ]
        sources += [
            AdjacentSatelliteInterference(
                name=a.name or f"Соседний спутник {a.longitude_deg:g}°",
                longitude_deg=a.longitude_deg,
                eirp_dbw=a.eirp_dbw,
                bandwidth=None if a.bandwidth_mhz is None else Frequency.from_mhz(a.bandwidth_mhz),
                center_offset_hz=a.center_offset_mhz * 1e6,
                orthogonal_polarization=a.orthogonal_polarization,
            )
            for a in request.adjacent_satellites
        ]
        if request.frequency_reuse is not None:
            sources.append(
                CrossPolarReuse(request.frequency_reuse.station_xpd_db, request.frequency_reuse.satellite_xpd_db)
            )
        return tuple(sources)

    @staticmethod
    def _build_satellite(request: LinkBudgetRequest) -> Satellite:
        position = request.propagation.satellite_position
        return Satellite(
            longitude_deg=position.longitude_deg,
            altitude=Distance.from_km(position.altitude_km),
            eirp_dbw=request.satellite.eirp_dbw,
            g_over_t_db_k=request.satellite.g_over_t_db_k,
        )

    @staticmethod
    def _manual_geometry(request: LinkBudgetRequest) -> LinkGeometry | None:
        """Geometry entered by the user overrides the computed one (both values required)."""
        prop = request.propagation
        if prop.elevation_deg is None or prop.slant_range_km is None:
            return None
        return LinkGeometry(Angle(prop.elevation_deg), Distance.from_km(prop.slant_range_km))

    # --- domain → DTO -------------------------------------------------------------------

    @staticmethod
    def _to_response(
        request: LinkBudgetRequest,
        budget: LinkBudget,
        station: EarthStation,
        amplifier_point: AmplifierOperatingPoint | None,
        result: LinkBudgetResult,
    ) -> LinkBudgetResponse:
        up: LegResult = result.uplink
        down: LegResult = result.downlink
        waveform = budget.waveform
        rx_chain = station.receive
        sky_loss = sky_attenuation_db(down.path_loss)

        return LinkBudgetResponse(
            geometry=GeometryResult(
                elevation_deg=round(result.geometry.elevation.degrees, 2),
                azimuth_deg=(
                    None
                    if result.geometry.azimuth is None
                    else round(result.geometry.azimuth.degrees, 2)
                ),
                slant_range_km=round(result.geometry.slant_range.km, 1),
                propagation_delay_ms=round(result.geometry.propagation_delay_ms, 2),
            ),
            uplink=UplinkResult(
                frequency_ghz=up.frequency.ghz,
                transmit=TransmitResult(
                    tx_power_dbw=round(station.transmit.power.dbw, 2),
                    antenna_gain_dbi=round(station.transmit.antenna.gain_dbi(up.frequency), 2),
                    eirp_dbw=round(up.eirp_dbw, 2),
                    amplifier=_amplifier_result(amplifier_point),
                ),
                path=_path_result(up.path_loss),
                losses=_losses_result(up.losses),
                satellite_g_over_t_db_k=up.g_over_t_db_k,
                cn_db=round(up.cn_db, 2),
            ),
            downlink=DownlinkResult(
                frequency_ghz=down.frequency.ghz,
                satellite_eirp_dbw=down.eirp_dbw,
                path=_path_result(down.path_loss),
                losses=_losses_result(down.losses),
                receive=ReceiveResult(
                    antenna_gain_dbi=round(rx_chain.antenna.gain_dbi(down.frequency), 2),
                    antenna_noise_temp_k=round(
                        rx_chain.antenna_noise_temperature_at(sky_loss).kelvin, 2
                    ),
                    receive_noise_temp_k=round(rx_chain.receiver_noise_temperature.kelvin, 2),
                    system_noise_temp_k=round(
                        rx_chain.system_noise_temperature_at(sky_loss).kelvin, 2
                    ),
                    g_over_t_db_k=round(down.g_over_t_db_k, 2),
                    g_over_t_clear_sky_db_k=round(rx_chain.g_over_t_db_k(down.frequency), 2),
                ),
                cn_db=round(down.cn_db, 2),
            ),
            performance=PerformanceResult(
                cn_uplink_db=round(up.cn_db, 2),
                cn_downlink_db=round(down.cn_db, 2),
                contributions=[
                    ContributionResult(
                        name=c.name,
                        cn_db=None if c.cn_db is None else round(c.cn_db, 2),
                        overlap_pct=round(c.overlap_fraction * 100, 1),
                        note=c.note,
                    )
                    for c in result.contributions
                ],
                cn_db=round(result.cn_db, 2),
                cn0_db_hz=round(result.cn0_dbhz, 2),
                symbol_rate_msps=round(waveform.symbol_rate_sps / 1e6, 3),
                bit_rate_mbps=round(waveform.bit_rate_bps / 1e6, 3),
                eb_n0_db=round(result.eb_n0_db, 2),
                required_eb_n0_db=round(result.required_eb_n0_db, 2),
                implementation_margin_db=request.link_params.implementation_margin_db,
                link_margin_db=round(result.link_margin_db, 2),
                is_viable=result.is_viable,
            ),
        )
