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
  sat_altitude_km: string
  availability_pct: string
  climate_zone: string
  elevation_deg: string
  slant_range_km: string

  frequency_ghz: string
  bandwidth_mhz: string
  modulation: string
  fec_rate: string
  roll_off: string
  implementation_margin_db: string
}

export const CLIMATE_ZONES = 'A B C D E F G H J K L M N P Q'.split(' ')

export const defaultForm: FormState = {
  tx_power_w: '10',
  tx_losses_db: '1.5',
  tx_diameter_m: '1.2',
  tx_efficiency: '0.65',

  rx_diameter_m: '1.8',
  rx_efficiency: '0.65',
  noise_figure_db: '1.2',
  line_loss_db: '0.5',
  antenna_noise_temp_k: '35',

  gs_latitude: '55.75',
  gs_longitude: '37.62',
  gs_altitude_m: '200',
  sat_longitude: '51.5',
  sat_altitude_km: '35786',
  availability_pct: '99.9',
  climate_zone: 'K',
  elevation_deg: '',
  slant_range_km: '',

  frequency_ghz: '12',
  bandwidth_mhz: '36',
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
    propagation: {
      ground_station: {
        latitude_deg: num(f.gs_latitude, 'Широта станции'),
        longitude_deg: num(f.gs_longitude, 'Долгота станции'),
        altitude_m: num(f.gs_altitude_m, 'Высота станции'),
      },
      satellite_position: {
        longitude_deg: num(f.sat_longitude, 'Долгота спутника'),
        altitude_km: num(f.sat_altitude_km, 'Высота орбиты'),
      },
      availability_pct: num(f.availability_pct, 'Доступность'),
      climate_zone: f.climate_zone,
      elevation_deg: optionalNum(f.elevation_deg, 'Угол места'),
      slant_range_km: optionalNum(f.slant_range_km, 'Наклонная дальность'),
    },
    link_params: {
      frequency_ghz: num(f.frequency_ghz, 'Частота'),
      bandwidth_hz: num(f.bandwidth_mhz, 'Полоса') * 1e6,
      modulation: f.modulation,
      fec_rate: f.fec_rate,
      roll_off_factor: num(f.roll_off, 'Roll-off'),
      implementation_margin_db: num(f.implementation_margin_db, 'Запас на реализацию'),
    },
  }
}
