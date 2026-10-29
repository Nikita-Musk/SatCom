import { buildReport, describeAssumption, describeSolution, formatReportCell, isCappedByTransponder, isUnreachable, transponderFitProblems, type ReportSection } from './budgetReport'
import type { BudgetResponse } from './budgetTypes'

const fmt = (value: number, digits = 2) => value.toLocaleString('ru-RU', { minimumFractionDigits: digits, maximumFractionDigits: digits })

/** Якорь раздела отчёта для быстрого перехода. */
const sectionId = (title: string) => `report-${title.toLowerCase().replace(/[^a-zа-яё0-9]+/g, '-').replace(/^-|-$/g, '')}`

function Section({ section }: { section: ReportSection }) {
  return (
    <section className="card report-section" id={sectionId(section.title)}>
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

/** Плитка с одной главной величиной результата. */
function Kpi({ label, value, unit, sub, tone }: { label: string; value: string; unit: string; sub?: string; tone?: 'ok' | 'bad' }) {
  return (
    <div className={`kpi${tone ? ` kpi-${tone}` : ''}`}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">
        {value} <span className="kpi-unit">{unit}</span>
      </div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </div>
  )
}

const marginTone = (margin: number): 'ok' | 'bad' => (margin >= -0.005 ? 'ok' : 'bad')

/** Отчёт бюджета линии в формате SatMaster: вердикт и все таблицы. */
export function BudgetReportView({ response }: { response: BudgetResponse }) {
  const sections = buildReport(response)
  const rainUp = response.cases.find((c) => c.name === 'Rain Up')?.end_to_end.excess_margin_db ?? 0
  const rainDown = response.cases.find((c) => c.name === 'Rain Dn')?.end_to_end.excess_margin_db ?? 0
  const clear = response.cases.find((c) => c.name === 'Clear')?.end_to_end.excess_margin_db ?? 0
  const sp = response.station_power
  const ss = response.space_segment
  const d = response.derived

  const solution = response.solution ? describeSolution(response.solution, response) : null
  const fitProblems = transponderFitProblems(response)
  // предупреждения на виду, справочные примечания свёрнуты
  const notes = response.validity ?? []
  const warnings = notes.filter((note) => note.severity === 'warning')
  const infos = notes.filter((note) => note.severity !== 'warning')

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
        <div className="verdict-margin">{MODE_TEXT[response.mode]}</div>
      </section>
      <div className="kpis" aria-label="Главные величины результата">
        <Kpi label="Мощность HPA (BUC)" value={fmt(sp.hpa_power_w)} unit="Вт" />
        <Kpi label="EIRP несущей" value={fmt(sp.eirp_per_carrier_dbw)} unit="дБВт" />
        <Kpi label="Запас: ясно" value={fmt(clear)} unit="дБ" tone={marginTone(clear)} sub="сверх требуемого Es/No" />
        <Kpi label="Запас: дождь на uplink" value={fmt(rainUp)} unit="дБ" tone={marginTone(rainUp)} />
        <Kpi label="Запас: дождь на downlink" value={fmt(rainDown)} unit="дБ" tone={marginTone(rainDown)} />
        <Kpi
          label="Общая доступность"
          value={fmt(response.space_segment.overall_availability_pct, 4)}
          unit="%"
          sub={`Uplink ${fmt(d.uplink_availability_pct, 4)} % × Downlink ${fmt(d.downlink_availability_pct, 4)} %`}
        />
        <Kpi label="Полоса транспондера (BW)" value={fmt(ss.bandwidth_used_pct, 1)} unit="%" tone={ss.bandwidth_used_pct > 100 ? 'bad' : undefined} sub={`${fmt(ss.allocated_bandwidth_mhz, 3)} МГц`} />
        <Kpi label="Мощность транспондера (PEB)" value={fmt(ss.power_used_pct, 1)} unit="%" tone={ss.power_used_pct > 100 ? 'bad' : undefined} sub={`${fmt(ss.power_equivalent_bandwidth_mhz, 3)} МГц`} />
      </div>
      <nav className="report-nav no-print" aria-label="Разделы отчёта">
        {(response.validity ?? []).length > 0 && <a href="#report-validity">Применимость</a>}
        {sections.map((section) => (
          <a key={section.title} href={`#${sectionId(section.title)}`}>
            {section.title}
          </a>
        ))}
      </nav>
      {notes.length > 0 && (
        <section className="card validity" id="report-validity" aria-label="Границы применимости результата">
          <h3>Границы применимости результата</h3>
          {warnings.length > 0 && (
            <ul>
              {warnings.map((note) => (
                <li key={note.code} className="validity-warning">
                  <strong>Внимание: </strong>
                  {note.message}
                </li>
              ))}
            </ul>
          )}
          {infos.length > 0 && (
            <details open={warnings.length === 0 && infos.length === 1}>
              <summary>К сведению ({infos.length})</summary>
              <ul>
                {infos.map((note) => (
                  <li key={note.code} className="validity-info">
                    {note.message}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>
      )}
      {response.assumptions.length > 0 && (
        <details className="card assumptions">
          <summary>
            Принято автоматически (AUTO)
            <span className="hint">{response.assumptions.length} — что программа выбрала сама; введите своё значение в полном виде, чтобы заменить</span>
          </summary>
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
        </details>
      )}
      {sections.map((section) => (
        <Section key={section.title} section={section} />
      ))}
    </div>
  )
}
