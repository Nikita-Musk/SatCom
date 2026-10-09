import math
from ..calculations.antenna import calculate_antenna_gain
from ..calculations.eirp import calculate_eirp
from ..calculations.fspl import calculate_fspl
from ..calculations.noise import (
    calculate_receiver_noise_temperature,
    calculate_system_noise_temperature,
)
from ..calculations.gt import calculate_g_over_t
from ..calculations.cn import calculate_cn, combine_cn_db
from ..calculations.power import calculate_watts_to_dbw
from ..calculations.modulation import (
    get_required_eb_n0_db,
    calculate_bit_rate_bps,
    calculate_symbol_rate_sps,
    calculate_link_margin_db,
    calculate_eb_n0,
)
from ..calculations.propagation import (
    calculate_atmospheric_loss,
    calculate_rain_loss,
)
from ..schemas.link_budget import (
    DownlinkResult,
    GeometryResult,
    LinkBudgetRequest,
    LinkBudgetResponse,
    PathResult,
    PerformanceResult,
    ReceiveResult,
    TransmitResult,
    UplinkResult,
)
from app.calculations.constants import LIGHT_SPEED_KM_S, MIN_ELEVATION_DEG
from app.calculations.geometry import calculate_link_geometry

def _path_losses(
    frequency_ghz: float, elevation_deg: float, slant_range_km: float, request: LinkBudgetRequest
) -> PathResult:
    """Потери на трассе (FSPL + газы + дождь) для одной частоты."""
    prop = request.propagation
    fspl = calculate_fspl(frequency_ghz=frequency_ghz, distance_km=slant_range_km)
    atm_loss = calculate_atmospheric_loss(
        frequency_ghz=frequency_ghz, elevation_deg=elevation_deg
    )
    rain_loss = calculate_rain_loss(
        frequency_ghz=frequency_ghz,
        elevation_deg=elevation_deg,
        climate_zone=prop.climate_zone.value,
        altitude_m=prop.ground_station.altitude_m,
        availability_pct=prop.availability_pct,
    )
    return PathResult(
        fspl_db=fspl,
        atmospheric_loss_db=atm_loss,
        rain_loss_db=rain_loss,
        total_path_loss_db=fspl + atm_loss + rain_loss,
    )


def _rounded_path(path: PathResult) -> PathResult:
    return PathResult(
        fspl_db=round(path.fspl_db, 2),
        atmospheric_loss_db=round(path.atmospheric_loss_db, 2),
        rain_loss_db=round(path.rain_loss_db, 2),
        total_path_loss_db=round(path.total_path_loss_db, 2),
    )


def calculate_link_budget(request: LinkBudgetRequest) -> LinkBudgetResponse:
    """
    Сквозной бюджет линии через прозрачный транспондер (bent pipe):
    uplink (станция → спутник) + downlink (спутник → станция).
    Помехи и интермодуляция пока не учитываются.
    """
    # --- БЛОК 0: Геометрия ---
    prop = request.propagation
    gs = prop.ground_station
    sat = prop.satellite_position
    link = request.link_params
    bandwidth_hz = link.bandwidth_hz
    bandwidth_db = 10 * math.log10(bandwidth_hz)

    if prop.elevation_deg is None or prop.slant_range_km is None:
        geo = calculate_link_geometry(
            station_lat_deg=gs.latitude_deg,
            station_lon_deg=gs.longitude_deg,
            satellite_lon_deg=sat.longitude_deg,
            satellite_alt_km=sat.altitude_km,
        )
        elevation_deg = geo.elevation_deg
        slant_range_km = geo.slant_range_km
        propagation_delay_ms = geo.propagation_delay_ms
    else:
        # Если параметры введены вручную, используем их
        elevation_deg = prop.elevation_deg
        slant_range_km = prop.slant_range_km
        # Рассчитываем задержку на основе ручного ввода дистанции
        propagation_delay_ms = (slant_range_km / LIGHT_SPEED_KM_S) * 1000

    # Проверка видимости спутника (горизонт)
    if elevation_deg <= 0:
        raise ValueError(
            f"Satellite is below the horizon for this location "
            f"(elevation = {elevation_deg:.2f}°). "
            f"Check ground station coordinates and satellite position."
        )
    # Модели атмосферы и дождя (ITU-R P.676/P.618) применимы от 5°
    if elevation_deg < MIN_ELEVATION_DEG:
        raise ValueError(
            f"Elevation {elevation_deg:.2f}° is below the minimum "
            f"{MIN_ELEVATION_DEG}° supported by the propagation models."
        )

    # --- БЛОК 1: Uplink (станция → спутник) ---
    tx = request.transmit_side
    tx_power_dbw = calculate_watts_to_dbw(tx.tx_power_w)
    tx_gain_dbi = calculate_antenna_gain(
        tx.antenna_diameter_m, link.uplink_frequency_ghz, tx.antenna_efficiency
    )
    station_eirp = calculate_eirp(
        tx_power_dbw=tx_power_dbw, antenna_gain_dbi=tx_gain_dbi, losses_db=tx.tx_losses_db
    )
    up_path = _path_losses(link.uplink_frequency_ghz, elevation_deg, slant_range_km, request)
    cn_up = calculate_cn(
        eirp_dbw=station_eirp,
        fspl_db=up_path.total_path_loss_db,
        g_over_t_db_k=request.satellite.g_over_t_db_k,
        bandwidth_hz=bandwidth_hz,
    )

    # --- БЛОК 2: Downlink (спутник → станция) ---
    rx = request.receive_side
    rx_gain = calculate_antenna_gain(
        rx.antenna_diameter_m, link.downlink_frequency_ghz, rx.antenna_efficiency
    )
    rx_noise_tmp = calculate_receiver_noise_temperature(rx.noise_figure_db)
    sys_noise_temp = calculate_system_noise_temperature(
        rx.antenna_noise_temp_k, rx_noise_tmp, rx.line_loss_db
    )
    g_over_t = calculate_g_over_t(antenna_gain_dbi=rx_gain, system_noise_temp_k=sys_noise_temp)
    down_path = _path_losses(link.downlink_frequency_ghz, elevation_deg, slant_range_km, request)
    cn_down = calculate_cn(
        eirp_dbw=request.satellite.eirp_dbw,
        fspl_db=down_path.total_path_loss_db,
        g_over_t_db_k=g_over_t,
        bandwidth_hz=bandwidth_hz,
    )

    # --- БЛОК 3: Суммарное качество ---
    cn = combine_cn_db(cn_up, cn_down)
    cn0 = cn + bandwidth_db

    bit_rate_bps = calculate_bit_rate_bps(
        bandwidth_hz=bandwidth_hz,
        modulation=link.modulation.value,
        fec_rate=link.fec_rate.value,
        roll_off_factor=link.roll_off_factor,
    )
    eb_n0 = calculate_eb_n0(cn0_dbhz=cn0, bit_rate_bps=bit_rate_bps)
    required_eb_n0 = get_required_eb_n0_db(
        modulation=link.modulation.value, fec_rate=link.fec_rate.value
    )
    margin = calculate_link_margin_db(
        eb_n0_db=eb_n0,
        required_eb_n0_db=required_eb_n0,
        implementation_margin_db=link.implementation_margin_db,
    )

    return LinkBudgetResponse(
        geometry=GeometryResult(
            elevation_deg=elevation_deg,
            slant_range_km=round(slant_range_km, 1),
            propagation_delay_ms=round(propagation_delay_ms, 2),
        ),
        uplink=UplinkResult(
            frequency_ghz=link.uplink_frequency_ghz,
            transmit=TransmitResult(
                tx_power_dbw=round(tx_power_dbw, 2),
                antenna_gain_dbi=round(tx_gain_dbi, 2),
                eirp_dbw=round(station_eirp, 2),
            ),
            path=_rounded_path(up_path),
            satellite_g_over_t_db_k=request.satellite.g_over_t_db_k,
            cn_db=round(cn_up, 2),
        ),
        downlink=DownlinkResult(
            frequency_ghz=link.downlink_frequency_ghz,
            satellite_eirp_dbw=request.satellite.eirp_dbw,
            path=_rounded_path(down_path),
            receive=ReceiveResult(
                antenna_gain_dbi=round(rx_gain, 2),
                receive_noise_temp_k=round(rx_noise_tmp, 2),
                system_noise_temp_k=round(sys_noise_temp, 2),
                g_over_t_db_k=round(g_over_t, 2),
            ),
            cn_db=round(cn_down, 2),
        ),
        performance=PerformanceResult(
            cn_uplink_db=round(cn_up, 2),
            cn_downlink_db=round(cn_down, 2),
            cn_db=round(cn, 2),
            cn0_db_hz=round(cn0, 2),
            symbol_rate_msps=round(calculate_symbol_rate_sps(bandwidth_hz, link.roll_off_factor) / 1e6, 3),
            bit_rate_mbps=round(bit_rate_bps / 1e6, 3),
            eb_n0_db=round(eb_n0, 2),
            required_eb_n0_db=round(required_eb_n0, 2),
            implementation_margin_db=link.implementation_margin_db,
            link_margin_db=round(margin, 2),
            is_viable=margin > 0,
        ),
    )
