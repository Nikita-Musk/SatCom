import { useState } from 'react'
import { BudgetPage } from './BudgetPage'
import { defaultBudgetForm, type BudgetForm } from './budgetForm'
import type { BudgetResponse } from './budgetTypes'
import { Tabs } from './Tabs'

const SECTIONS = ['Быстрый расчёт', 'Бюджет линии'] as const
type Section = (typeof SECTIONS)[number]

export default function App() {
  const [section, setSection] = useState<Section>('Быстрый расчёт')
  // Состояние общее: быстрый расчёт и полный бюджет — два вида одной формы и одного движка
  const [form, setForm] = useState<BudgetForm>(defaultBudgetForm)
  const [response, setResponse] = useState<BudgetResponse | null>(null)

  return (
    <main>
      <header>
        <h1>SatCom</h1>
        <p>Бюджет спутниковой линии: uplink + транспондер + downlink, DVB-S2</p>
      </header>

      <nav className="nav">
        <Tabs tabs={SECTIONS} active={section} onChange={setSection} />
      </nav>

      <BudgetPage
        view={section === 'Быстрый расчёт' ? 'quick' : 'full'}
        form={form}
        onFormChange={setForm}
        response={response}
        onResponse={setResponse}
      />
    </main>
  )
}
