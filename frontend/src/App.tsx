import { useEffect, useState } from 'react'
import { Analysis } from './Analysis'
import { BudgetPage } from './BudgetPage'
import { defaultBudgetForm, fromBudgetRequest, toBudgetRequest, type BudgetForm } from './budgetForm'
import type { BudgetResponse, ScenarioSummary } from './budgetTypes'
import { defaultNetworkForm, type NetworkForm } from './networkForm'
import { NetworkPage } from './NetworkPage'
import { loadStored, saveStored } from './persist'
import type { NetworkResponse } from './networkTypes'
import { SatmasterCompare } from './SatmasterCompare'
import { Scenarios } from './Scenarios'
import { Tabs } from './Tabs'

const SECTIONS = ['Быстрый расчёт', 'Бюджет линии', 'Сеть', 'Анализ', 'Сценарии', 'Сверка SatMaster'] as const
type Section = (typeof SECTIONS)[number]

/**
 * Форма, сохранённая до 2026-10-29 (в ней ещё нет поля pilots): тогда C/IM одной несущей по умолчанию был выключен,
 * а теперь включён, как у SatMaster, — старое «выключено» было умолчанием, а не выбором, и заменяется новым умолчанием.
 */
const upgradeStoredBudgetForm = (stored: Record<string, unknown>) =>
  'pilots' in stored ? stored : { ...stored, c_over_im_for_lone_carrier: defaultBudgetForm.c_over_im_for_lone_carrier }

const storedSection = (): Section => {
  const section = loadStored<string>('section', SECTIONS[0])
  return (SECTIONS as readonly string[]).includes(section) ? (section as Section) : SECTIONS[0]
}

export default function App() {
  const [section, setSection] = useState<Section>(storedSection)
  // Состояние общее: быстрый расчёт и полный бюджет — два вида одной формы и одного движка;
  // анализ и сценарии работают с теми же введёнными данными. Формы и раздел запоминаются в браузере.
  const [form, setForm] = useState<BudgetForm>(() => loadStored('budgetForm', defaultBudgetForm, upgradeStoredBudgetForm))
  const [response, setResponse] = useState<BudgetResponse | null>(null)
  // данные, по которым посчитан показанный результат: если форма с тех пор изменилась, результат устарел
  const [responseForm, setResponseForm] = useState<BudgetForm | null>(null)
  const [activeScenario, setActiveScenario] = useState<ScenarioSummary | null>(null)
  const [networkForm, setNetworkForm] = useState<NetworkForm>(() => loadStored('networkForm', defaultNetworkForm))
  const [networkResponse, setNetworkResponse] = useState<NetworkResponse | null>(null)
  const [networkResponseForm, setNetworkResponseForm] = useState<NetworkForm | null>(null)

  useEffect(() => saveStored('budgetForm', form), [form])
  useEffect(() => saveStored('networkForm', networkForm), [networkForm])
  useEffect(() => saveStored('section', section), [section])

  const showResponse = (next: BudgetResponse | null, calculatedFor?: BudgetForm) => {
    setResponse(next)
    setResponseForm(next ? (calculatedFor ?? form) : null)
  }
  const showNetworkResponse = (next: NetworkResponse | null, calculatedFor?: NetworkForm) => {
    setNetworkResponse(next)
    setNetworkResponseForm(next ? (calculatedFor ?? networkForm) : null)
  }

  const buildRequest = () => toBudgetRequest(form)

  return (
    <main>
      <header>
        <h1>SatCom</h1>
        <p>Бюджет спутниковой линии: uplink, транспондер, downlink · DVB-S2 / S2X</p>
      </header>

      <nav className="nav">
        <Tabs tabs={SECTIONS} active={section} onChange={setSection} />
      </nav>

      {(section === 'Быстрый расчёт' || section === 'Бюджет линии') && (
        <BudgetPage
          view={section === 'Быстрый расчёт' ? 'quick' : 'full'}
          form={form}
          onFormChange={setForm}
          response={response}
          stale={response !== null && responseForm !== null && JSON.stringify(responseForm) !== JSON.stringify(form)}
          onResponse={showResponse}
        />
      )}
      {section === 'Сеть' && (
        <NetworkPage
          form={networkForm}
          onFormChange={setNetworkForm}
          response={networkResponse}
          stale={networkResponse !== null && networkResponseForm !== null && JSON.stringify(networkResponseForm) !== JSON.stringify(networkForm)}
          onResponse={showNetworkResponse}
        />
      )}
      {section === 'Анализ' && <Analysis buildRequest={buildRequest} />}
      {section === 'Сверка SatMaster' && (
        <SatmasterCompare
          onOpen={(request) => {
            setForm(fromBudgetRequest(request))
            showResponse(null)
            setActiveScenario(null)
            setSection('Бюджет линии')
          }}
        />
      )}
      {section === 'Сценарии' && (
        <Scenarios
          buildRequest={buildRequest}
          active={activeScenario}
          onLoad={(request, scenario) => {
            setForm(fromBudgetRequest(request))
            showResponse(null)
            setActiveScenario(scenario)
          }}
        />
      )}
    </main>
  )
}
