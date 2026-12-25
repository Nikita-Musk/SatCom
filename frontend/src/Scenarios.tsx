import { useCallback, useEffect, useState } from 'react'
import { calculateBudget, createScenario, deleteScenario, getScenario, listScenarios, updateScenario } from './api'
import type { BudgetRequest, BudgetResponse, ScenarioSummary } from './budgetTypes'
import { bestIndex, COMPARISON_METRICS } from './compare'

interface ScenariosProps {
  /** Запрос из текущих полей формы; бросает Error, если поле заполнено неверно. */
  buildRequest: () => BudgetRequest
  /** Загрузить сохранённый сценарий в форму. */
  onLoad: (request: BudgetRequest, scenario: ScenarioSummary) => void
  /** Сценарий, который сейчас открыт в форме (его можно обновить). */
  active: ScenarioSummary | null
}

interface Compared {
  scenario: ScenarioSummary
  result: BudgetResponse | null
  error: string | null
}

const fmt = (v: number) => v.toLocaleString('ru-RU', { maximumFractionDigits: 2 })
const formatDate = (iso: string) => new Date(iso).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' })
const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

const LEGACY_NOTE =
  'Сценарий сохранён в старом формате (бюджет одной станции) и не открывается. Его можно удалить или перезаписать текущими данными кнопкой «Обновить».'

export function Scenarios({ buildRequest, onLoad, active }: ScenariosProps) {
  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([])
  const [name, setName] = useState(active?.name ?? '')
  const [description, setDescription] = useState(active?.description ?? '')
  const [selected, setSelected] = useState<number[]>([])
  const [compared, setCompared] = useState<Compared[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const refresh = useCallback(async () => {
    try {
      setScenarios(await listScenarios())
    } catch (e) {
      setError(message(e))
    }
  }, [])
  useEffect(() => {
    let cancelled = false
    listScenarios()
      .then((list) => !cancelled && setScenarios(list))
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [])

  async function guarded(action: () => Promise<void>) {
    setError(null)
    setBusy(true)
    try {
      await action()
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(false)
    }
  }

  const saveNew = () =>
    guarded(async () => {
      const saved = await createScenario(name.trim(), description, buildRequest())
      if (saved.request) onLoad(saved.request, saved)
      await refresh()
    })

  const updateActive = () =>
    guarded(async () => {
      if (!active) return
      const saved = await updateScenario(active.id, name.trim(), description, buildRequest())
      if (saved.request) onLoad(saved.request, saved)
      await refresh()
    })

  const open = (scenario: ScenarioSummary) =>
    guarded(async () => {
      const full = await getScenario(scenario.id)
      if (full.request === null) throw new Error(`«${scenario.name}»: ${LEGACY_NOTE}`)
      setName(full.name)
      setDescription(full.description)
      onLoad(full.request, full)
    })

  const remove = (scenario: ScenarioSummary) =>
    guarded(async () => {
      if (!window.confirm(`Удалить сценарий «${scenario.name}»?`)) return
      await deleteScenario(scenario.id)
      setSelected((ids) => ids.filter((id) => id !== scenario.id))
      setCompared(null)
      await refresh()
    })

  const toggle = (id: number) => setSelected((ids) => (ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]))

  const compare = () =>
    guarded(async () => {
      const chosen = scenarios.filter((s) => selected.includes(s.id))
      setCompared(
        await Promise.all(
          chosen.map(async (scenario): Promise<Compared> => {
            try {
              const full = await getScenario(scenario.id)
              if (full.request === null) throw new Error(LEGACY_NOTE)
              return { scenario, result: await calculateBudget(full.request), error: null }
            } catch (e) {
              return { scenario, result: null, error: message(e) }
            }
          }),
        ),
      )
    })

  const computed = compared?.filter((c) => c.result !== null) ?? []

  return (
    <div>
      <section className="card">
        <h3>Сохранить текущие параметры</h3>
        <p className="hint">Сохраняется то, что введено в «Быстром расчёте» и «Бюджете линии»; пустые поля остаются AUTO.</p>
        <div className="row-fields">
          <label className="field">
            <span className="field-label">Название</span>
            <input type="text" value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="field">
            <span className="field-label">Описание (необязательно)</span>
            <input type="text" value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
        </div>
        <div className="actions">
          <button type="button" onClick={saveNew} disabled={busy || name.trim() === ''}>
            Сохранить как новый
          </button>
          {active && (
            <button type="button" className="secondary" onClick={updateActive} disabled={busy || name.trim() === ''}>
              Обновить «{active.name}»
            </button>
          )}
        </div>
        {active && <p className="hint">Сейчас в форме открыт сценарий «{active.name}».</p>}
      </section>

      {error && <pre className="error">{error}</pre>}

      <section className="card">
        <h3>Сохранённые сценарии</h3>
        {scenarios.length === 0 ? (
          <p className="hint">Пока нет сохранённых сценариев.</p>
        ) : (
          <table>
            <tbody>
              {scenarios.map((s) => (
                <tr key={s.id}>
                  <td>
                    <input type="checkbox" aria-label={`Сравнить ${s.name}`} checked={selected.includes(s.id)} onChange={() => toggle(s.id)} />
                  </td>
                  <td>
                    <strong>{s.name}</strong>
                    {s.description && <div className="hint">{s.description}</div>}
                  </td>
                  <td className="unit-cell">{formatDate(s.updated_at)}</td>
                  <td className="row-actions">
                    <button type="button" className="secondary" onClick={() => open(s)} disabled={busy}>Открыть</button>
                    <button type="button" className="secondary" onClick={() => remove(s)} disabled={busy}>Удалить</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="actions">
          <button type="button" onClick={compare} disabled={busy || selected.length < 2}>
            {busy ? 'Считаю…' : `Сравнить выбранные (${selected.length})`}
          </button>
        </div>
      </section>

      {compared && (
        <section className="card">
          <h3>Сравнение</h3>
          {compared.filter((c) => c.error).map((c) => (
            <p key={c.scenario.id} className="hint hint-error">«{c.scenario.name}»: {c.error}</p>
          ))}
          {computed.length > 0 && (
            <table className="compare-table">
              <thead>
                <tr>
                  <th />
                  {computed.map((c) => <th key={c.scenario.id}>{c.scenario.name}</th>)}
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>Связь</td>
                  {computed.map((c) => (
                    <td key={c.scenario.id} className={c.result!.link_works ? 'cell-ok' : 'cell-bad'}>
                      {c.result!.link_works ? 'обеспечивается' : 'не обеспечивается'}
                    </td>
                  ))}
                </tr>
                {COMPARISON_METRICS.map((metric) => {
                  const values = computed.map((c) => metric.value(c.result!))
                  const best = bestIndex(values, metric.better)
                  return (
                    <tr key={metric.label}>
                      <td>{metric.label}, {metric.unit}</td>
                      {values.map((v, i) => (
                        <td key={computed[i].scenario.id} className={i === best ? 'num best-cell' : 'num'}>{fmt(v)}</td>
                      ))}
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}
        </section>
      )}
    </div>
  )
}
