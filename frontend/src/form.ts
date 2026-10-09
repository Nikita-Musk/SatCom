import { parseCoordinate, type Axis } from './coordinates'
import type { LinkBudgetRequest } from './types'

export interface InterferenceRow {
  name: string
  c_over_i_db: string
  bandwidth_mhz: string // '' — как у несущей
  center_offset_mhz: string
}

export interface AdjacentSatelliteRow {
  name: string
  longitude: string // с буквой полушария: 53.5E
  eirp_dbw: string
  bandwidth_mhz: string // '' — как у несущей
  center_offset_mhz: string
  orthogonal_polarization: boolean
}

export const ANTENNA_PATTERNS = ['ITU-R S.580-6', 'ITU-R S.465-6']

/**
 * Поля формы. Числа хранятся строками (см. NumberField), чтобы можно было печатать "1." и "-".
 * Значения по умолчанию — пример из link_test.py.
 */
export interface FormState {
  // Общие: станция и спутник
  gs_latitude: string
  gs_longitude: string
  gs_altitude_m: string
  sat_longitude: string
  availability_pct: string
  polarization_tilt_deg: string
  // Общие: сигнал
  bandwidth_mhz: string
  modem_id: string // '' — стандарт DVB-S2
  modulation: string
  fec_rate: string
  roll_off: string
  implementation_margin_db: string
  // Uplink
  uplink_frequency_ghz: string
  tx_power_w: string
  amplifier_enabled: boolean
  amplifier_type: string
  amplifier_ibo_db: string // '' — рекомендованный для ModCod
  tx_losses_db: string
  tx_diameter_m: string
  tx_efficiency: string
  tx_pointing_error_deg: string
  tx_polarization_error_deg: string
  sat_g_over_t_db_k: string
  // Downlink
  downlink_frequency_ghz: string
  sat_eirp_dbw: string
  rx_diameter_m: string
  rx_efficiency: string
  noise_figure_db: string
  line_loss_db: string
  antenna_noise_temp_k: string
  rx_pointing_error_deg: string
  rx_polarization_error_deg: string
  // Помехи
  antenna_pattern: string
  adjacent_satellites: AdjacentSatelliteRow[]
  reuse_enabled: boolean
  station_xpd_db: string
  satellite_xpd_db: string
  interference: InterferenceRow[]
}

export type StringField = {
  [K in keyof FormState]: FormState[K] extends string ? K : never
}[keyof FormState]

export const defaultForm: FormState = {
  gs_latitude: '55.75N',
  gs_longitude: '37.62E',
  gs_altitude_m: '200',
  sat_longitude: '51.5E',
  availability_pct: '99.9',
  polarization_tilt_deg: '45',

  bandwidth_mhz: '36',
  modem_id: '',
  modulation: 'QPSK',
  fec_rate: '3/4',
  roll_off: '0.2',
  implementation_margin_db: '1',

  uplink_frequency_ghz: '14',
  tx_power_w: '100',
  amplifier_enabled: false,
  amplifier_type: 'TWTA',
  amplifier_ibo_db: '',
  tx_losses_db: '1.5',
  tx_diameter_m: '3.7',
  tx_efficiency: '0.65',
  tx_pointing_error_deg: '0',
  tx_polarization_error_deg: '0',
  // Значения-заглушки: реальные EIRP и G/T в точке станции вводятся вручную
  sat_g_over_t_db_k: '3',

  downlink_frequency_ghz: '12',
  sat_eirp_dbw: '50',
  rx_diameter_m: '1.8',
  rx_efficiency: '0.65',
  noise_figure_db: '1.2',
  line_loss_db: '0.5',
  antenna_noise_temp_k: '35',
  rx_pointing_error_deg: '0',
  rx_polarization_error_deg: '0',

  antenna_pattern: 'ITU-R S.580-6',
  adjacent_satellites: [],
  reuse_enabled: false,
  station_xpd_db: '30',
  satellite_xpd_db: '30',
  interference: [],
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

function coordinate(value: string, axis: Axis, label: string): number {
  const result = parseCoordinate(value, axis)
  if (!result.ok) throw new Error(`Поле «${label}»: ${result.error}`)
  return result.value
}

/** Собирает запрос к API из строк формы. Бросает Error с понятным текстом, если поле не число. */
export function toRequest(f: FormState): LinkBudgetRequest {
  return {
    transmit_side: {
      tx_power_w: num(f.tx_power_w, f.amplifier_enabled ? 'Насыщенная мощность усилителя' : 'Мощность передатчика'),
      tx_losses_db: num(f.tx_losses_db, 'Потери в тракте передачи'),
      antenna_diameter_m: num(f.tx_diameter_m, 'Диаметр антенны (Uplink)'),
      antenna_efficiency: num(f.tx_efficiency, 'КПД антенны (Uplink)'),
      pointing_error_deg: num(f.tx_pointing_error_deg, 'Ошибка наведения (Uplink)'),
      polarization_error_deg: num(f.tx_polarization_error_deg, 'Ошибка поляризации (Uplink)'),
      amplifier: f.amplifier_enabled
        ? { type: f.amplifier_type, ibo_db: optionalNum(f.amplifier_ibo_db, 'IBO усилителя') }
        : undefined,
    },
    receive_side: {
      antenna_diameter_m: num(f.rx_diameter_m, 'Диаметр антенны (Downlink)'),
      antenna_efficiency: num(f.rx_efficiency, 'КПД антенны (Downlink)'),
      noise_figure_db: num(f.noise_figure_db, 'Шум-фактор LNB'),
      line_loss_db: num(f.line_loss_db, 'Потери в фидере (Downlink)'),
      antenna_noise_temp_k: num(f.antenna_noise_temp_k, 'Шумовая температура антенны'),
      pointing_error_deg: num(f.rx_pointing_error_deg, 'Ошибка наведения (Downlink)'),
      polarization_error_deg: num(f.rx_polarization_error_deg, 'Ошибка поляризации (Downlink)'),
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
      polarization_tilt_deg: num(f.polarization_tilt_deg, 'Поляризация'),
    },
    link_params: {
      uplink_frequency_ghz: num(f.uplink_frequency_ghz, 'Частота Uplink'),
      downlink_frequency_ghz: num(f.downlink_frequency_ghz, 'Частота Downlink'),
      bandwidth_hz: num(f.bandwidth_mhz, 'Полоса') * 1e6,
      modem_id: f.modem_id === '' ? undefined : Number(f.modem_id),
      modulation: f.modulation,
      fec_rate: f.fec_rate,
      roll_off_factor: num(f.roll_off, 'Roll-off'),
      implementation_margin_db: num(f.implementation_margin_db, 'Запас на реализацию'),
    },
    interference: f.interference.map((row, index) => ({
      name: row.name.trim() || `Помеха ${index + 1}`,
      c_over_i_db: num(row.c_over_i_db, `C/I помехи ${index + 1}`),
      bandwidth_mhz: optionalNum(row.bandwidth_mhz, `Ширина помехи ${index + 1}`),
      center_offset_mhz: row.center_offset_mhz.trim() === '' ? 0 : num(row.center_offset_mhz, `Смещение помехи ${index + 1}`),
    })),
    adjacent_satellites: f.adjacent_satellites.map((row, index) => ({
      name: row.name.trim() || undefined,
      longitude_deg: coordinate(row.longitude, 'lon', `Долгота соседнего спутника ${index + 1}`),
      eirp_dbw: num(row.eirp_dbw, `EIRP соседнего спутника ${index + 1}`),
      bandwidth_mhz: optionalNum(row.bandwidth_mhz, `Ширина несущей соседнего спутника ${index + 1}`),
      center_offset_mhz:
        row.center_offset_mhz.trim() === '' ? 0 : num(row.center_offset_mhz, `Смещение соседнего спутника ${index + 1}`),
      orthogonal_polarization: row.orthogonal_polarization,
    })),
    frequency_reuse: f.reuse_enabled
      ? {
          station_xpd_db: num(f.station_xpd_db, 'XPD антенны станции'),
          satellite_xpd_db: num(f.satellite_xpd_db, 'XPD антенны спутника'),
        }
      : undefined,
    antenna_pattern: f.antenna_pattern,
  }
}
