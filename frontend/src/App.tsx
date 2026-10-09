import { useEffect, useState, type FormEvent } from 'react'
import { calculateLinkBudget, fetchModCods, fetchModems } from './api'
import { Analysis } from './Analysis'
import { BudgetPage } from './BudgetPage'
import { defaultBudgetForm, type BudgetForm } from './budgetForm'
import type { BudgetResponse } from './budgetTypes'
import { downloadCsv, resultToCsv } from './exportCsv'
import { defaultForm, fromRequest, toRequest, type FormState } from './form'
import { DownlinkInputs, GeneralInputs, InterferenceEditor, UplinkInputs, type SetField } from './Inputs'
import { DownlinkResults, Summary, UplinkResults } from './Results'
import { Scenarios } from './Scenarios'
import { Tabs } from './Tabs'
import type { LinkBudgetRequest, LinkBudgetResponse, ModCodInfo, ModemInfo, ScenarioSummary } from './types'

const TABS = ['Uplink', 'Downlink'] as const
type Tab = (typeof TABS)[number]

const SECTIONS = ['Бюджет линии', 'Быстрый расчёт', 'Анализ', 'Сценарии'] as const
type Section = (typeof SECTIONS)[number]

export default function App() {
  const [form, setForm] = useState<FormState>(defaultForm)
  const [modcods, setModcods] = useState<ModCodInfo[]>([])
  const [modems, setModems] = useState<ModemInfo[]>([])
  const [result, setResult] = useState<LinkBudgetResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [tab, setTab] = useState<Tab>('Uplink')
  const [section, setSection] = useState<Section>('Бюджет линии')
  const [budgetForm, setBudgetForm] = useState<BudgetForm>(defaultBudgetForm)
  const [budgetResponse, setBudgetResponse] = useState<BudgetResponse | null>(null)
  const [activeScenario, setActiveScenario] = useState<ScenarioSummary | null>(null)

  const set: SetField = (key, value) => setForm((prev) => ({ ...prev, [key]: value }))

  useEffect(() => {
    fetchModems()
      .then(setModems)
      .catch((e: Error) => setError(e.message))
  }, [])

  // ModCod зависят от выбранного модема (пустой выбор — стандарт DVB-S2)
  useEffect(() => {
    const modemId = form.modem_id === '' ? undefined : Number(form.modem_id)
    fetchModCods(modemId)
      .then((list) => {
        setModcods(list)
        // Если текущая пара модуляция/FEC не поддерживается — выбираем первую доступную
        setForm((prev) => {
          if (list.some((m) => m.modulation === prev.modulation && m.fec_rate === prev.fec_rate)) {
            return prev
          }
          const fallback = list.find((m) => m.modulation === prev.modulation) ?? list[0]
          return fallback ? { ...prev, modulation: fallback.modulation, fec_rate: fallback.fec_rate } : prev
        })
      })
      .catch((e: Error) => setError(e.message))
  }, [form.modem_id])

  const buildRequest = (): LinkBudgetRequest => toRequest(form)

  function loadScenario(request: LinkBudgetRequest, scenario: ScenarioSummary) {
    setForm(fromRequest(request))
    setActiveScenario(scenario)
    setResult(null)
    setError(null)
    setSection('Быстрый расчёт')
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setLoading(true)
    try {
      setResult(await calculateLinkBudget(toRequest(form)))
    } catch (e) {
      setResult(null)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  const filename = `satcom-${(activeScenario?.name ?? 'расчёт').replace(/[^\p{L}\p{N}_-]+/gu, '_')}.csv`

  return (
    <main>
      <header>
        <h1>SatCom</h1>
        <p>Сквозной расчёт бюджета спутниковой линии, DVB-S2</p>
      </header>

      <nav className="nav">
        <Tabs tabs={SECTIONS} active={section} onChange={setSection} />
      </nav>
      {activeScenario && <p className="hint">Сценарий: «{activeScenario.name}»</p>}

      {section === 'Бюджет линии' && (
        <BudgetPage form={budgetForm} onFormChange={setBudgetForm} response={budgetResponse} onResponse={setBudgetResponse} />
      )}

      {section === 'Быстрый расчёт' && (
        <>
          <form onSubmit={onSubmit}>
            <GeneralInputs form={form} set={set} modems={modems} modcods={modcods} />

            <Tabs tabs={TABS} active={tab} onChange={setTab} />
            {tab === 'Uplink' ? <UplinkInputs form={form} set={set} /> : <DownlinkInputs form={form} set={set} />}

            <InterferenceEditor form={form} set={set} />

            <div className="actions">
              <button type="submit" disabled={loading}>
                {loading ? 'Считаю…' : 'Рассчитать'}
              </button>
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  setForm(defaultForm)
                  setActiveScenario(null)
                }}
              >
                Сбросить
              </button>
            </div>
          </form>

          {error && <pre className="error">{error}</pre>}
          {result && (
            <div className="results">
              <div className="actions no-print">
                <button type="button" className="secondary" onClick={() => downloadCsv(filename, resultToCsv(result))}>
                  Скачать CSV
                </button>
                <button type="button" className="secondary" onClick={() => window.print()}>
                  Печать / PDF
                </button>
              </div>
              <Summary result={result} />
              <div className="no-print">
                <Tabs tabs={TABS} active={tab} onChange={setTab} />
                {tab === 'Uplink' ? <UplinkResults result={result} /> : <DownlinkResults result={result} />}
              </div>
              <div className="print-only">
                <h2>Uplink</h2>
                <UplinkResults result={result} />
                <h2>Downlink</h2>
                <DownlinkResults result={result} />
              </div>
            </div>
          )}
        </>
      )}

      {section === 'Анализ' && <Analysis buildRequest={buildRequest} />}
      {section === 'Сценарии' && <Scenarios buildRequest={buildRequest} onLoad={loadScenario} active={activeScenario} />}
    </main>
  )
}
