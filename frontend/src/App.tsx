import { useState } from 'react'
import { Analysis } from './Analysis'
import { BudgetPage } from './BudgetPage'
import { defaultBudgetForm, fromBudgetRequest, toBudgetRequest, type BudgetForm } from './budgetForm'
import type { BudgetResponse, ScenarioSummary } from './budgetTypes'
import { defaultNetworkForm, type NetworkForm } from './networkForm'
import { NetworkPage } from './NetworkPage'
import type { NetworkResponse } from './networkTypes'
import { SatmasterCompare } from './SatmasterCompare'
import { Scenarios } from './Scenarios'
import { Tabs } from './Tabs'

const SECTIONS = ['Быстрый расчёт', 'Бюджет линии', 'Сеть', 'Анализ', 'Сценарии', 'Сверка SatMaster'] as const
type Section = (typeof SECTIONS)[number]

export default function App() {
  const [section, setSection] = useState<Section>('Быстрый расчёт')
  // Состояние общее: быстрый расчёт и полный бюджет — два вида одной формы и одного движка;
  // анализ и сценарии работают с теми же введёнными данными
  const [form, setForm] = useState<BudgetForm>(defaultBudgetForm)
  const [response, setResponse] = useState<BudgetResponse | null>(null)
  const [activeScenario, setActiveScenario] = useState<ScenarioSummary | null>(null)
  const [networkForm, setNetworkForm] = useState<NetworkForm>(defaultNetworkForm)
  const [networkResponse, setNetworkResponse] = useState<NetworkResponse | null>(null)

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
          onResponse={setResponse}
        />
      )}
      {section === 'Сеть' && <NetworkPage form={networkForm} onFormChange={setNetworkForm} response={networkResponse} onResponse={setNetworkResponse} />}
      {section === 'Анализ' && <Analysis buildRequest={buildRequest} />}
      {section === 'Сверка SatMaster' && (
        <SatmasterCompare
          onOpen={(request) => {
            setForm(fromBudgetRequest(request))
            setResponse(null)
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
            setResponse(null)
            setActiveScenario(scenario)
          }}
        />
      )}
    </main>
  )
}
