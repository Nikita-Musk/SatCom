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
  const { geometry: g, transmit: t, path: p, receive: r, performance: q } = result
  return (
    <div className="results">
      <section className={`verdict ${q.is_viable ? 'ok' : 'bad'}`}>
        <div className="verdict-title">
          {q.is_viable ? 'Связь возможна' : 'Связь невозможна'}
        </div>
        <div className="verdict-margin">
          Запас по линии: <strong>{q.link_margin_db.toFixed(2)} дБ</strong>
        </div>
      </section>

      <div className="grid">
        <Table
          title="Геометрия"
          rows={[
            ['Угол места', g.elevation_deg, '°'],
            ['Наклонная дальность', g.slant_range_km, 'км'],
            ['Задержка (в одну сторону)', g.propagation_delay_ms, 'мс'],
          ]}
        />
        <Table
          title="Передатчик"
          rows={[
            ['Мощность', t.tx_power_dbw, 'дБВт'],
            ['Усиление антенны', t.antenna_gain_dbi, 'дБи'],
            ['ЭИИМ (EIRP)', t.eirp_dbw, 'дБВт'],
          ]}
        />
        <Table
          title="Потери на трассе"
          rows={[
            ['Свободное пространство (FSPL)', p.fspl_db, 'дБ'],
            ['Атмосфера', p.atmospheric_loss_db, 'дБ'],
            ['Дождь', p.rain_loss_db, 'дБ'],
            ['Итого', p.total_path_loss_db, 'дБ'],
          ]}
        />
        <Table
          title="Приёмник"
          rows={[
            ['Усиление антенны', r.antenna_gain_dbi, 'дБи'],
            ['Шумовая температура приёмника', r.receive_noise_temp_k, 'К'],
            ['Шумовая температура системы', r.system_noise_temp_k, 'К'],
            ['G/T', r.g_over_t_db_k, 'дБ/К'],
          ]}
        />
        <Table
          title="Качество связи"
          rows={[
            ['C/N', q.cn_db, 'дБ'],
            ['C/N0', q.cn0_db_hz, 'дБГц'],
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
