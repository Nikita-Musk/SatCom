import type { LinkBudgetResponse } from './types'

type Row = [section: string, parameter: string, value: string | number | null, unit: string]

/** Все числа результата одной таблицей: раздел, параметр, значение, единица. */
export function resultRows(r: LinkBudgetResponse): Row[] {
  const rows: Row[] = [
    ['Геометрия', 'Угол места', r.geometry.elevation_deg, '°'],
    ['Геометрия', 'Азимут', r.geometry.azimuth_deg, '°'],
    ['Геометрия', 'Наклонная дальность', r.geometry.slant_range_km, 'км'],
    ['Геометрия', 'Задержка (в одну сторону)', r.geometry.propagation_delay_ms, 'мс'],
  ]
  const path = (section: string, p: LinkBudgetResponse['uplink']['path']) =>
    rows.push(
      [section, 'Свободное пространство (FSPL)', p.fspl_db, 'дБ'],
      [section, 'Газы атмосферы', p.atmospheric_loss_db, 'дБ'],
      [section, 'Дождь', p.rain_loss_db, 'дБ'],
      [section, 'Облака', p.cloud_loss_db, 'дБ'],
      [section, 'Сцинтилляции', p.scintillation_loss_db, 'дБ'],
      [section, 'Атмосфера суммарно (ITU-R P.618)', p.atmospheric_total_db, 'дБ'],
      [section, 'Итого потери на трассе', p.total_path_loss_db, 'дБ'],
    )

  const u = r.uplink
  rows.push(['Uplink', 'Частота', u.frequency_ghz, 'ГГц'])
  if (u.transmit.amplifier) {
    const a = u.transmit.amplifier
    rows.push(
      ['Uplink', `Усилитель ${a.type}: насыщенная мощность`, a.saturated_power_dbw, 'дБВт'],
      ['Uplink', 'IBO', a.ibo_db, 'дБ'],
      ['Uplink', 'OBO', a.obo_db, 'дБ'],
    )
  }
  rows.push(
    ['Uplink', 'Мощность на выходе', u.transmit.tx_power_dbw, 'дБВт'],
    ['Uplink', 'Усиление антенны', u.transmit.antenna_gain_dbi, 'дБи'],
    ['Uplink', 'EIRP станции', u.transmit.eirp_dbw, 'дБВт'],
    ['Uplink', 'Потери на наведение', u.losses.pointing_db, 'дБ'],
    ['Uplink', 'Потери на поляризацию', u.losses.polarization_db, 'дБ'],
  )
  path('Uplink', u.path)
  rows.push(['Uplink', 'G/T спутника', u.satellite_g_over_t_db_k, 'дБ/К'], ['Uplink', 'C/N Uplink', u.cn_db, 'дБ'])

  const d = r.downlink
  rows.push(['Downlink', 'Частота', d.frequency_ghz, 'ГГц'], ['Downlink', 'EIRP спутника', d.satellite_eirp_dbw, 'дБВт'])
  path('Downlink', d.path)
  rows.push(
    ['Downlink', 'Усиление антенны', d.receive.antenna_gain_dbi, 'дБи'],
    ['Downlink', 'Потери на наведение', d.losses.pointing_db, 'дБ'],
    ['Downlink', 'Потери на поляризацию', d.losses.polarization_db, 'дБ'],
    ['Downlink', 'Шумовая температура антенны (с дождём)', d.receive.antenna_noise_temp_k, 'К'],
    ['Downlink', 'Шумовая температура приёмника', d.receive.receive_noise_temp_k, 'К'],
    ['Downlink', 'Шумовая температура системы', d.receive.system_noise_temp_k, 'К'],
    ['Downlink', 'G/T станции (ясное небо)', d.receive.g_over_t_clear_sky_db_k, 'дБ/К'],
    ['Downlink', 'G/T станции (с дождём)', d.receive.g_over_t_db_k, 'дБ/К'],
    ['Downlink', 'C/N Downlink', d.cn_db, 'дБ'],
  )

  const q = r.performance
  for (const c of q.contributions) {
    rows.push(['Состав шума', c.name, c.cn_db === null ? 'вне полосы' : c.cn_db, 'дБ'])
  }
  rows.push(
    ['Итог', 'C/N суммарный', q.cn_db, 'дБ'],
    ['Итог', 'C/N0', q.cn0_db_hz, 'дБГц'],
    ['Итог', 'Символьная скорость', q.symbol_rate_msps, 'Мсимв/с'],
    ['Итог', 'Информационная скорость', q.bit_rate_mbps, 'Мбит/с'],
    ['Итог', 'Eb/N0', q.eb_n0_db, 'дБ'],
    ['Итог', 'Требуемый Eb/N0', q.required_eb_n0_db, 'дБ'],
    ['Итог', 'Запас на реализацию', q.implementation_margin_db, 'дБ'],
    ['Итог', 'Запас по линии', q.link_margin_db, 'дБ'],
    ['Итог', 'Связь возможна', q.is_viable ? 'да' : 'нет', ''],
  )
  return rows
}

function cell(value: string | number | null): string {
  // Русский Excel ждёт десятичную запятую и разделитель «;»
  const text = value === null ? '' : typeof value === 'number' ? String(value).replace('.', ',') : value
  return /[";\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

/** CSV для Excel: разделитель «;», десятичная запятая, BOM для кириллицы. */
export function toCsv(header: string[], rows: (string | number | null)[][]): string {
  const lines = [header, ...rows].map((row) => row.map(cell).join(';'))
  return '﻿' + lines.join('\r\n') + '\r\n'
}

export const resultToCsv = (r: LinkBudgetResponse): string =>
  toCsv(['Раздел', 'Параметр', 'Значение', 'Единица'], resultRows(r))

export function downloadCsv(filename: string, content: string): void {
  const url = URL.createObjectURL(new Blob([content], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
