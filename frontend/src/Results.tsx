import type { LinkBudgetResponse } from './types'

type Row = [label: string, value: number, unit: string]

function Table({ title, rows }: { title: string; rows: Row[] }) {
  return (
    <section className="card">
      <h3>{title}</h3>
      <table>
        <tbody>
          {rows.map(([label, value, unit]) => (
            <tr key={label}>
              <td>{label}</td>
              <td className="num">{value.toLocaleString('ru-RU', { maximumFractionDigits: 2 })}</td>
              <td className="unit-cell">{unit}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

export function Results({ result }: { result: LinkBudgetResponse }) {
  const { geometry: g, uplink: u, downlink: d, performance: q } = result
  const pathRows = (p: LinkBudgetResponse['uplink']['path']): Row[] => [
    ['Свободное пространство (FSPL)', p.fspl_db, 'дБ'],
    ['Газы атмосферы', p.atmospheric_loss_db, 'дБ'],
    ['Дождь', p.rain_loss_db, 'дБ'],
    ['Облака', p.cloud_loss_db, 'дБ'],
    ['Сцинтилляции', p.scintillation_loss_db, 'дБ'],
    ['Атмосфера суммарно (ITU-R P.618)', p.atmospheric_total_db, 'дБ'],
    ['Итого потери', p.total_path_loss_db, 'дБ'],
  ]
  return (
    <div className="results">
      <section className={`verdict ${q.is_viable ? 'ok' : 'bad'}`}>
        <div className="verdict-title">
          {q.is_viable ? 'Связь возможна' : 'Связь невозможна'}
        </div>
        <div className="verdict-margin">
          Запас по линии: <strong>{q.link_margin_db.toFixed(2)} дБ</strong>
          {' · '}C/N суммарный: <strong>{q.cn_db.toFixed(2)} дБ</strong>
          {' · '}Скорость: <strong>{q.bit_rate_mbps.toFixed(2)} Мбит/с</strong>
        </div>
      </section>

      <div className="grid">
        <Table
          title="Геометрия"
          rows={[
            ['Угол места', g.elevation_deg, '°'],
            ...(g.azimuth_deg === null ? [] : ([['Азимут', g.azimuth_deg, '°']] as Row[])),
            ['Наклонная дальность', g.slant_range_km, 'км'],
            ['Задержка (в одну сторону)', g.propagation_delay_ms, 'мс'],
          ]}
        />
        <Table
          title={`Uplink, ${u.frequency_ghz} ГГц — станция → спутник`}
          rows={[
            ['Мощность передатчика', u.transmit.tx_power_dbw, 'дБВт'],
            ['Усиление антенны станции', u.transmit.antenna_gain_dbi, 'дБи'],
            ['EIRP станции', u.transmit.eirp_dbw, 'дБВт'],
            ...pathRows(u.path),
            ['G/T спутника', u.satellite_g_over_t_db_k, 'дБ/К'],
            ['C/N uplink', u.cn_db, 'дБ'],
          ]}
        />
        <Table
          title={`Downlink, ${d.frequency_ghz} ГГц — спутник → станция`}
          rows={[
            ['EIRP спутника', d.satellite_eirp_dbw, 'дБВт'],
            ...pathRows(d.path),
            ['Усиление антенны станции', d.receive.antenna_gain_dbi, 'дБи'],
            ['Шумовая температура антенны (с дождём)', d.receive.antenna_noise_temp_k, 'К'],
            ['Шумовая температура приёмника', d.receive.receive_noise_temp_k, 'К'],
            ['Шумовая температура системы', d.receive.system_noise_temp_k, 'К'],
            ['G/T станции (ясное небо)', d.receive.g_over_t_clear_sky_db_k, 'дБ/К'],
            ['G/T станции (с дождём)', d.receive.g_over_t_db_k, 'дБ/К'],
            ['C/N downlink', d.cn_db, 'дБ'],
          ]}
        />
        <Table
          title="Суммарное качество связи"
          rows={[
            ['C/N uplink', q.cn_uplink_db, 'дБ'],
            ['C/N downlink', q.cn_downlink_db, 'дБ'],
            ['C/N суммарный', q.cn_db, 'дБ'],
            ['C/N0', q.cn0_db_hz, 'дБГц'],
            ['Символьная скорость', q.symbol_rate_msps, 'Мсимв/с'],
            ['Информационная скорость', q.bit_rate_mbps, 'Мбит/с'],
            ['Eb/N0', q.eb_n0_db, 'дБ'],
            ['Требуемый Eb/N0', q.required_eb_n0_db, 'дБ'],
            ['Запас на реализацию', q.implementation_margin_db, 'дБ'],
            ['Запас по линии', q.link_margin_db, 'дБ'],
          ]}
        />
      </div>
    </div>
  )
}
