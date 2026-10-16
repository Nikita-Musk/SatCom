import { buildReport, describeAssumption, describeSolution, formatReportCell, isCappedByTransponder, isUnreachable, transponderFitProblems, type ReportSection } from './budgetReport'
import type { BudgetResponse } from './budgetTypes'

const fmt = (value: number, digits = 2) => value.toLocaleString('ru-RU', { minimumFractionDigits: digits, maximumFractionDigits: digits })

function Section({ section }: { section: ReportSection }) {
  return (
    <section className="card report-section">
      <h3>{section.title}</h3>
      <table className="report-table">
        {section.columns.length > 1 && (
          <thead>
            <tr>
              <th />
              {section.columns.map((c) => <th key={c} className="num">{c}</th>)}
              <th />
            </tr>
          </thead>
        )}
        <tbody>
          {section.rows.map((row) => (
            <tr key={row.label}>
              <td>{row.label}</td>
              {row.values.map((value, i) => (
                <td
                  key={i}
                  className={`num${row.margin && typeof value === 'number' ? (value >= -0.005 ? ' cell-ok' : ' cell-bad') : ''}`}
                >
                  {formatReportCell(row, value)}
                </td>
              ))}
              <td className="unit-cell">{row.unit}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

const MODE_TEXT: Record<BudgetResponse['mode'], string> = {
  sized: 'Мощность и разбиение доступности подобраны автоматически (минимальная мощность HPA).',
  eirp: 'EIRP задан; доступность между участками разделена так, чтобы запасы в обоих дождевых случаях были равны.',
  hpa_power: 'Мощность HPA задана; доступность между участками разделена так, чтобы запасы в обоих дождевых случаях были равны.',
}

/** Отчёт бюджета линии в формате SatMaster: вердикт и все таблицы. */
export function BudgetReportView({ response }: { response: BudgetResponse }) {
  const sections = buildReport(response)
  const rainUp = response.cases.find((c) => c.name === 'Rain Up')?.end_to_end.excess_margin_db ?? 0
  const rainDown = response.cases.find((c) => c.name === 'Rain Dn')?.end_to_end.excess_margin_db ?? 0
  const clear = response.cases.find((c) => c.name === 'Clear')?.end_to_end.excess_margin_db ?? 0
  const sp = response.station_power
  const d = response.derived

  const solution = response.solution ? describeSolution(response.solution, response) : null
  const fitProblems = transponderFitProblems(response)

  return (
    <div className="results">
      {solution && (
        <section className={`verdict solution ${solution.ok ? 'ok' : 'bad'}`}>
          <div className="verdict-title">{solution.title}</div>
          <div className="verdict-margin">{solution.detail}</div>
        </section>
      )}
      <section className={`verdict ${response.link_works ? 'ok' : 'bad'}`}>
        <div className="verdict-title">
          {response.link_works
            ? 'Связь обеспечивается на заданной доступности'
            : isUnreachable(response)
              ? 'Связь не обеспечивается: требуемый Es/No недостижим ни при какой мощности (помехи, интермодуляция или downlink)'
              : isCappedByTransponder(response)
                ? 'Расчёт неосуществим: транспондер не даёт нужной мощности'
                : fitProblems.length > 0
                  ? 'Расчёт неосуществим: несущая не помещается в транспондер'
                  : 'Связь не обеспечивается: запас отрицателен'}
        </div>
        {fitProblems.map((problem) => (
          <div key={problem} className="verdict-margin">{problem}</div>
        ))}
        <div className="verdict-margin">
          EIRP несущей: <strong>{fmt(sp.eirp_per_carrier_dbw)} дБВт</strong>
          {' · '}HPA: <strong>{fmt(sp.hpa_power_w)} Вт</strong>
          {' · '}Общая доступность: <strong>{fmt(response.space_segment.overall_availability_pct, 4)} %</strong>
          {' = '}Uplink {fmt(d.uplink_availability_pct, 4)} % × Downlink {fmt(d.downlink_availability_pct, 4)} %
        </div>
        <div className="verdict-margin">
          Запас сверх требуемого Es/No: ясно <strong>{fmt(clear)} дБ</strong>
          {' · '}дождь на uplink <strong>{fmt(rainUp)} дБ</strong>
          {' · '}дождь на downlink <strong>{fmt(rainDown)} дБ</strong>
        </div>
        <div className="verdict-margin">{MODE_TEXT[response.mode]}</div>
      </section>
      {(response.validity ?? []).length > 0 && (
        <section className="card validity" aria-label="Границы применимости результата">
          <h3>Границы применимости результата</h3>
          <ul>
            {(response.validity ?? []).map((note) => (
              <li key={note.code} className={`validity-${note.severity}`}>
                <strong>{note.severity === 'warning' ? 'Внимание: ' : 'К сведению: '}</strong>
                {note.message}
              </li>
            ))}
          </ul>
        </section>
      )}
      {response.assumptions.length > 0 && (
        <section className="card assumptions">
          <h3>Принято автоматически (AUTO)</h3>
          <p className="hint">Эти поля не были заполнены; программа выбрала значения сама. Введите своё значение в полном виде, чтобы заменить выбор.</p>
          <table className="report-table">
            <tbody>
              {response.assumptions.map((a) => {
                const row = describeAssumption(a)
                return (
                  <tr key={a.key}>
                    <td>{row.label}</td>
                    <td className="num">{row.value}</td>
                    <td className="source">{row.source}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </section>
      )}
      {sections.map((section) => (
        <Section key={section.title} section={section} />
      ))}
    </div>
  )
}
