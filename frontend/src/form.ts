import { parseCoordinate, type Axis } from './coordinates'
import type { LinkBudgetRequest } from './types'

/** Все поля формы — строки (см. NumberField). Значения по умолчанию = пример из link_test.py. */
export interface FormState {
  tx_power_w: string
  tx_losses_db: string
  tx_diameter_m: string
  tx_efficiency: string

  rx_diameter_m: string
  rx_efficiency: string
  noise_figure_db: string
  line_loss_db: string
  antenna_noise_temp_k: string

  gs_latitude: string
  gs_longitude: string
  gs_altitude_m: string
  sat_longitude: string
  sat_eirp_dbw: string
  sat_g_over_t_db_k: string
  availability_pct: string
  climate_zone: string // '' — авто, по картам ITU-R P.837
  rain_rate_001: string // '' — из карт ITU-R P.837
  polarization_tilt_deg: string
  elevation_deg: string
  slant_range_km: string

  uplink_frequency_ghz: string
  downlink_frequency_ghz: string
  bandwidth_mhz: string
  modem_id: string // '' — стандарт DVB-S2
  modulation: string
  fec_rate: string
  roll_off: string
  implementation_margin_db: string
}

export const CLIMATE_ZONES = 'A B C D E F G H J K L M N P Q'.split(' ')

export const defaultForm: FormState = {
  tx_power_w: '100',
  tx_losses_db: '1.5',
  tx_diameter_m: '3.7',
  tx_efficiency: '0.65',

  rx_diameter_m: '1.8',
  rx_efficiency: '0.65',
  noise_figure_db: '1.2',
  line_loss_db: '0.5',
  antenna_noise_temp_k: '35',

  gs_latitude: '55.75N',
  gs_longitude: '37.62E',
  gs_altitude_m: '200',
  sat_longitude: '51.5E',
  // Значения-заглушки: реальные EIRP и G/T в точке станции вводятся вручную
  sat_eirp_dbw: '50',
  sat_g_over_t_db_k: '3',
  availability_pct: '99.9',
  climate_zone: '',
  rain_rate_001: '',
  polarization_tilt_deg: '45',
  elevation_deg: '',
  slant_range_km: '',

  uplink_frequency_ghz: '14',
  downlink_frequency_ghz: '12',
  bandwidth_mhz: '36',
  modem_id: '',
  modulation: 'QPSK',
  fec_rate: '3/4',
  roll_off: '0.2',
  implementation_margin_db: '1',
}

function num(value: string, label: string): number {
  const parsed = Number(value.trim().replace(',', '.'))
  if (value.trim() === '' || !Number.isFinite(parsed)) {
    throw new Error(`Поле «${label}» должно быть числом`)
  }
  return parsed
}

function coordinate(value: string, axis: Axis, label: string): number {
  const result = parseCoordinate(value, axis)
  if (!result.ok) throw new Error(`Поле «${label}»: ${result.error}`)
  return result.value
}

function optionalNum(value: string, label: string): number | undefined {
  return value.trim() === '' ? undefined : num(value, label)
}

/** Собирает запрос к API из строк формы. Бросает Error с понятным текстом, если поле не число. */
export function toRequest(f: FormState): LinkBudgetRequest {
  return {
    transmit_side: {
      tx_power_w: num(f.tx_power_w, 'Мощность передатчика'),
      tx_losses_db: num(f.tx_losses_db, 'Потери в тракте передачи'),
      antenna_diameter_m: num(f.tx_diameter_m, 'Диаметр антенны (Tx)'),
      antenna_efficiency: num(f.tx_efficiency, 'КПД антенны (Tx)'),
    },
    receive_side: {
      antenna_diameter_m: num(f.rx_diameter_m, 'Диаметр антенны (Rx)'),
      antenna_efficiency: num(f.rx_efficiency, 'КПД антенны (Rx)'),
      noise_figure_db: num(f.noise_figure_db, 'Шум-фактор LNB'),
      line_loss_db: num(f.line_loss_db, 'Потери в фидере (Rx)'),
      antenna_noise_temp_k: num(f.antenna_noise_temp_k, 'Шумовая температура антенны'),
    },
    satellite: {
      eirp_dbw: num(f.sat_eirp_dbw, 'EIRP спутника'),
      g_over_t_db_k: num(f.sat_g_over_t_db_k, 'G/T спутника'),
    },
    propagation: {
      ground_station: {
        latitude_deg: coordinate(f.gs_latitude, 'lat', 'Широта станции'),
        longitude_deg: coordinate(f.gs_longitude, 'lon', 'Долгота станции'),
        altitude_m: num(f.gs_altitude_m, 'Высота станции'),
      },
      satellite_position: {
        longitude_deg: coordinate(f.sat_longitude, 'lon', 'Долгота спутника'),
      },
      availability_pct: num(f.availability_pct, 'Доступность'),
      climate_zone: f.climate_zone === '' ? undefined : f.climate_zone,
      rain_rate_001_mm_h: optionalNum(f.rain_rate_001, 'Интенсивность дождя R0.01'),
      polarization_tilt_deg: num(f.polarization_tilt_deg, 'Наклон поляризации'),
      elevation_deg: optionalNum(f.elevation_deg, 'Угол места'),
      slant_range_km: optionalNum(f.slant_range_km, 'Наклонная дальность'),
    },
    link_params: {
      uplink_frequency_ghz: num(f.uplink_frequency_ghz, 'Частота uplink'),
      downlink_frequency_ghz: num(f.downlink_frequency_ghz, 'Частота downlink'),
      bandwidth_hz: num(f.bandwidth_mhz, 'Полоса') * 1e6,
      modem_id: f.modem_id === '' ? undefined : Number(f.modem_id),
      modulation: f.modulation,
      fec_rate: f.fec_rate,
      roll_off_factor: num(f.roll_off, 'Roll-off'),
      implementation_margin_db: num(f.implementation_margin_db, 'Запас на реализацию'),
    },
  }
}
