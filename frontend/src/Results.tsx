import type { LinkBudgetResponse, PathResult } from './types'

type Row = [label: string, value: number, unit: string]

const fmt = (value: number) => value.toLocaleString('ru-RU', { maximumFractionDigits: 2 })

function Table({ title, rows }: { title: string; rows: Row[] }) {
  return (
    <section className="card">
      <h3>{title}</h3>
      <table>
        <tbody>
          {rows.map(([label, value, unit]) => (
            <tr key={label}>
              <td>{label}</td>
              <td className="num">{fmt(value)}</td>
              <td className="unit-cell">{unit}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

type ContributionData = LinkBudgetResponse['performance']['contributions'][number]

/** Из чего складывается шум: тепловой C/N участков и каждая помеха с долей мощности в полосе. */
function Contributions({ contributions, total }: { contributions: ContributionData[]; total: number }) {
  return (
    <section className="card">
      <h3>Состав шума (C/N, C/I)</h3>
      <table>
        <tbody>
          {contributions.map((c) => (
            <tr key={c.name}>
              <td>
                {c.name}
                {c.note && <div className="hint">{c.note}</div>}
                {c.overlap_pct < 100 && <div className="hint">В полосе несущей: {fmt(c.overlap_pct)} % мощности помехи</div>}
              </td>
              <td className="num">{c.cn_db === null ? 'вне полосы' : fmt(c.cn_db)}</td>
              <td className="unit-cell">{c.cn_db === null ? '' : 'дБ'}</td>
            </tr>
          ))}
          <tr>
            <td><strong>Суммарный C/N</strong></td>
            <td className="num">{fmt(total)}</td>
            <td className="unit-cell">дБ</td>
          </tr>
        </tbody>
      </table>
    </section>
  )
}

const pathRows = (p: PathResult): Row[] => [
  ['Свободное пространство (FSPL)', p.fspl_db, 'дБ'],
  ['Газы атмосферы', p.atmospheric_loss_db, 'дБ'],
  ['Дождь', p.rain_loss_db, 'дБ'],
  ['Облака', p.cloud_loss_db, 'дБ'],
  ['Сцинтилляции', p.scintillation_loss_db, 'дБ'],
  ['Атмосфера суммарно (ITU-R P.618)', p.atmospheric_total_db, 'дБ'],
  ['Итого потери на трассе', p.total_path_loss_db, 'дБ'],
]

/** Итог: вердикт, геометрия и состав шума. Показывается всегда. */
export function Summary({ result }: { result: LinkBudgetResponse }) {
  const { geometry: g, performance: q } = result
  return (
    <>
      <section className={`verdict ${q.is_viable ? 'ok' : 'bad'}`}>
        <div className="verdict-title">{q.is_viable ? 'Связь возможна' : 'Связь невозможна'}</div>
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
        <Contributions contributions={q.contributions} total={q.cn_db} />
        <Table
          title="Суммарное качество связи"
          rows={[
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
    </>
  )
}

export function UplinkResults({ result }: { result: LinkBudgetResponse }) {
  const u = result.uplink
  const amp = u.transmit.amplifier
  const ampRows: Row[] = amp
    ? [
        ['Насыщенная мощность усилителя', amp.saturated_power_dbw, 'дБВт'],
        [`IBO (${amp.type})`, amp.ibo_db, 'дБ'],
        ['OBO', amp.obo_db, 'дБ'],
      ]
    : []
  return (
    <div className="grid">
      <Table
        title={`Передатчик станции, ${u.frequency_ghz} ГГц`}
        rows={[
          ...ampRows,
          ['Мощность на выходе', u.transmit.tx_power_dbw, 'дБВт'],
          ['Усиление антенны', u.transmit.antenna_gain_dbi, 'дБи'],
          ['EIRP станции', u.transmit.eirp_dbw, 'дБВт'],
          ['Потери на наведение', u.losses.pointing_db, 'дБ'],
          ['Потери на поляризацию', u.losses.polarization_db, 'дБ'],
        ]}
      />
      <Table title="Потери на трассе" rows={pathRows(u.path)} />
      <Table
        title="Спутник и результат"
        rows={[
          ['G/T спутника', u.satellite_g_over_t_db_k, 'дБ/К'],
          ['C/N Uplink', u.cn_db, 'дБ'],
        ]}
      />
    </div>
  )
}

export function DownlinkResults({ result }: { result: LinkBudgetResponse }) {
  const d = result.downlink
  return (
    <div className="grid">
      <Table
        title={`Спутник, ${d.frequency_ghz} ГГц`}
        rows={[['EIRP спутника', d.satellite_eirp_dbw, 'дБВт']]}
      />
      <Table title="Потери на трассе" rows={pathRows(d.path)} />
      <Table
        title="Приёмник станции"
        rows={[
          ['Усиление антенны', d.receive.antenna_gain_dbi, 'дБи'],
          ['Потери на наведение', d.losses.pointing_db, 'дБ'],
          ['Потери на поляризацию', d.losses.polarization_db, 'дБ'],
          ['Шумовая температура антенны (с дождём)', d.receive.antenna_noise_temp_k, 'К'],
          ['Шумовая температура приёмника', d.receive.receive_noise_temp_k, 'К'],
          ['Шумовая температура системы', d.receive.system_noise_temp_k, 'К'],
          ['G/T станции (ясное небо)', d.receive.g_over_t_clear_sky_db_k, 'дБ/К'],
          ['G/T станции (с дождём)', d.receive.g_over_t_db_k, 'дБ/К'],
          ['C/N Downlink', d.cn_db, 'дБ'],
        ]}
      />
    </div>
  )
}
