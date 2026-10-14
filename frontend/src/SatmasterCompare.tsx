import { useState } from 'react'
import { compareSatmaster } from './api'
import type { BudgetRequest, SatmasterCompareResult, SatmasterWeather } from './budgetTypes'
import { RadioField } from './Field'
import {
  formatDifference,
  formatValue,
  groupBySection,
  onlyDifferences,
  rowStatus,
  verdictOf,
  WEATHER_CHOICES,
  WEATHER_HINT,
} from './satmasterRows'

interface SatmasterCompareProps {
  /** Открыть входные данные отчёта в форме бюджета линии. */
  onOpen: (request: BudgetRequest) => void
}

const STATUS_TEXT = { ok: 'совпало', known: 'известное расхождение', bad: 'расхождение' } as const

export function SatmasterCompare({ onOpen }: SatmasterCompareProps) {
  const [html, setHtml] = useState('')
  const [fileName, setFileName] = useState('')
  const [weather, setWeather] = useState<SatmasterWeather>('itu')
  const [result, setResult] = useState<SatmasterCompareResult | null>(null)
  const [onlyBad, setOnlyBad] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function readFile(file: File | undefined) {
    if (!file) return
    setFileName(file.name)
    setHtml(await file.text())
    setResult(null)
  }

  async function run() {
    setError(null)
    setLoading(true)
    try {
      setResult(await compareSatmaster(html, weather))
    } catch (e) {
      setResult(null)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  return (
    <section className="card" aria-label="Сверка с отчётом SatMaster Pro">
      <h3>Сверка с отчётом SatMaster Pro</h3>
      <p className="legend-note">
        Загрузите HTML-страницу отчёта SatMaster Pro (Output Page) или вставьте её текст: по входным данным отчёта бюджет
        пересчитывается программой, и каждая строка сравнивается с напечатанной. Отчёт не сохраняется.
      </p>
      <label className="field">
        <span className="field-label">Файл отчёта (.html)</span>
        <input type="file" accept=".html,.htm,text/html" onChange={(e) => void readFile(e.target.files?.[0])} />
        {fileName && <span className="hint">{fileName}</span>}
      </label>
      <label className="field">
        <span className="field-label">или текст страницы</span>
        <textarea
          rows={4}
          value={html}
          onChange={(e) => {
            setHtml(e.target.value)
            setResult(null)
          }}
          placeholder="<html>…</html>"
        />
      </label>
      <RadioField
        label="Что сравнивать"
        value={weather}
        choices={WEATHER_CHOICES}
        onChange={(v) => setWeather(v as SatmasterWeather)}
        hint={WEATHER_HINT[weather]}
      />
      <div className="actions">
        <button type="button" disabled={loading || html.trim() === ''} onClick={() => void run()}>
          {loading ? 'Сверяю…' : 'Сверить'}
        </button>
        {result && (
          <button type="button" className="secondary" onClick={() => onOpen(result.request)}>
            Открыть входные данные в форме
          </button>
        )}
      </div>
      {error && <pre className="error">{error}</pre>}

      {result && <CompareReport result={result} onlyBad={onlyBad} onOnlyBad={setOnlyBad} />}
    </section>
  )
}

interface CompareReportProps {
  result: SatmasterCompareResult
  onlyBad: boolean
  onOnlyBad: (value: boolean) => void
}

/** Итог сверки: вердикт, пояснения и таблицы по разделам отчёта. */
export function CompareReport({ result, onlyBad, onOnlyBad }: CompareReportProps) {
  const verdict = verdictOf(result)
  const shown = onlyBad ? onlyDifferences(result.rows) : result.rows
  const titleLine = Object.entries(result.title).filter(([key]) => key !== 'Coverage')
  return (
    <div className="results">
      <div className={`verdict-line ${verdict.tone}`}>{verdict.text}</div>
      {titleLine.length > 0 && (
        <p className="legend-note">{titleLine.map(([key, value]) => `${key}: ${value}`).join(' · ')}</p>
      )}
      {result.notes.map((note) => (
        <p key={note} className="legend-note">
          {note}
        </p>
      ))}
      <label className="checkbox">
        <input type="checkbox" checked={onlyBad} onChange={(e) => onOnlyBad(e.target.checked)} />
        Только расхождения
      </label>
      {groupBySection(shown).map((group) => (
        <div key={group.section} className="report-section">
          <h4>{group.section}</h4>
          <table className="report-table compare-table">
            <thead>
              <tr>
                <th>Строка</th>
                <th>Колонка</th>
                <th className="num">SatMaster</th>
                <th className="num">SatCom</th>
                <th className="num">Разность</th>
                <th className="num">Допуск</th>
                <th>Итог</th>
              </tr>
            </thead>
            <tbody>
              {group.rows.map((row) => {
                const status = rowStatus(row)
                return (
                  <tr key={`${row.label}|${row.column}`} title={row.known || undefined}>
                    <td>{row.label}</td>
                    <td>{row.column || '—'}</td>
                    <td className="num">{formatValue(row.reported, row.label)}</td>
                    <td className="num">{formatValue(row.ours, row.label)}</td>
                    <td className="num">{formatDifference(row)}</td>
                    <td className="num">±{row.tolerance.toLocaleString('ru-RU', { maximumFractionDigits: 4 })}</td>
                    <td className={status === 'ok' ? 'cell-ok' : status === 'bad' ? 'cell-bad' : undefined}>
                      {STATUS_TEXT[status]}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ))}
      {result.known_differences > 0 &&
        [...new Set(result.rows.filter((r) => r.known).map((r) => r.known))].map((reason) => (
          <p key={reason} className="legend-note">
            Известное расхождение: {reason}
          </p>
        ))}
    </div>
  )
}
