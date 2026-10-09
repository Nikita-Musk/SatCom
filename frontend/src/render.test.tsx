import { renderToString } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { Analysis } from './Analysis'
import App from './App'
import { BudgetDownlinkInputs, BudgetGeneralInputs, BudgetUplinkInputs } from './BudgetInputs'
import { BudgetPage } from './BudgetPage'
import { BudgetReportView } from './BudgetReportView'
import { defaultBudgetForm } from './budgetForm'
import type { BudgetResponse } from './budgetTypes'
import budgetResponse from './fixtures/budget-response.json'
import budgetSolution from './fixtures/budget-solution.json'
import { Chart } from './Chart'
import { Scenarios } from './Scenarios'
import response from './fixtures/response.json'
import { defaultForm, toRequest } from './form'
import { DownlinkInputs, GeneralInputs, InterferenceEditor, UplinkInputs } from './Inputs'
import { DownlinkResults, Summary, UplinkResults } from './Results'
import type { LinkBudgetResponse } from './types'

// Ответ реального бэкенда (запрос с усилителем, потерями и помехами)
const result = response as LinkBudgetResponse
const noop = () => {}

describe('rendering', () => {
  it('renders the whole app with both tabs', () => {
    const html = renderToString(<App />)
    expect(html).toContain('Uplink')
    expect(html).toContain('Downlink')
    expect(html).toContain('Рассчитать')
  })

  it('renders every input group', () => {
    const props = { form: defaultForm, set: noop }
    const general = renderToString(<GeneralInputs {...props} modems={[]} modcods={[]} />)
    expect(general).toContain('Широта станции')
    expect(general).toContain('Погода берётся из карт ITU-R')
    expect(general).not.toContain('Климатическая зона')
    expect(renderToString(<UplinkInputs {...props} />)).toContain('G/T в точке станции')
    expect(renderToString(<DownlinkInputs {...props} />)).toContain('EIRP в точке станции')
    const interference = renderToString(<InterferenceEditor {...props} />)
    expect(interference).toContain('Добавить помеху')
    expect(interference).toContain('Добавить соседний спутник')
    expect(interference).toContain('ITU-R S.580-6')
  })

  it('shows amplifier fields only when enabled', () => {
    const off = renderToString(<UplinkInputs form={defaultForm} set={noop} />)
    const on = renderToString(<UplinkInputs form={{ ...defaultForm, amplifier_enabled: true }} set={noop} />)
    expect(off).not.toContain('Тип усилителя')
    expect(on).toContain('Тип усилителя')
    expect(on).toContain('Насыщенная мощность усилителя')
  })

  it('renders interference rows', () => {
    const form = {
      ...defaultForm,
      interference: [{ name: 'ASI', c_over_i_db: '28', bandwidth_mhz: '72', center_offset_mhz: '' }],
      adjacent_satellites: [
        { name: '', longitude: '53.5E', eirp_dbw: '50', bandwidth_mhz: '', center_offset_mhz: '', orthogonal_polarization: false },
      ],
    }
    const html = renderToString(<InterferenceEditor form={form} set={noop} />)
    expect(html).toContain('Удалить')
    expect(html).toContain('Ширина помехи, МГц')
    expect(html).toContain('Ортогональная поляризация')
  })

  it('renders the summary with every noise contribution', () => {
    const html = renderToString(<Summary result={result} />)
    expect(html).toContain('Связь возможна')
    expect(html).toContain('Состав шума')
    expect(html).toContain('Соседний спутник 53.5°')
    expect(html).toContain('Интермодуляция')
    expect(html).toContain('Кросс-поляризация (Downlink)')
  })

  it('renders uplink details including the amplifier and station losses', () => {
    const html = renderToString(<UplinkResults result={result} />)
    expect(html).toContain('IBO (TWTA)')
    expect(html).toContain('Потери на наведение')
    expect(html).toContain('Облака')
  })

  it('renders downlink details with rain sky noise', () => {
    const html = renderToString(<DownlinkResults result={result} />)
    expect(html).toContain('G/T станции (с дождём)')
    expect(html).toContain('Шумовая температура антенны (с дождём)')
  })

  it('omits the amplifier rows when none is used', () => {
    const plain = { ...result, uplink: { ...result.uplink, transmit: { ...result.uplink.transmit, amplifier: null } } }
    expect(renderToString(<UplinkResults result={plain} />)).not.toContain('IBO (')
  })

  it('shows the share of interferer power inside the carrier band and out-of-band interferers', () => {
    // React вставляет <!-- --> между соседними текстовыми узлами
    const html = renderToString(<Summary result={result} />).replaceAll('<!-- -->', '')
    expect(html).toContain('В полосе несущей: 50 % мощности помехи')
    expect(html).toContain('вне полосы')
    expect(html).toContain('S.580-6')
  })

  it('shows the cross-polar reuse inputs only when enabled', () => {
    const off = renderToString(<InterferenceEditor form={defaultForm} set={noop} />)
    const on = renderToString(<InterferenceEditor form={{ ...defaultForm, reuse_enabled: true }} set={noop} />)
    expect(off).not.toContain('XPD антенны станции')
    expect(on).toContain('XPD антенны станции')
    expect(on).toContain('P.618')
  })

  it('shows the three sections in the navigation', () => {
    const html = renderToString(<App />)
    for (const name of ['Бюджет линии', 'Быстрый расчёт', 'Анализ', 'Сценарии']) expect(html).toContain(name)
  })

  it('renders a chart with lines, ticks, a reference line and a legend', () => {
    const html = renderToString(
      <Chart
        xLabel="Диаметр, м"
        yLabel="Запас, дБ"
        referenceY={0}
        series={[{ name: 'Запас', color: 'red', points: [{ x: 1, y: -2 }, { x: 2, y: 1 }, { x: 3, y: 4 }] }]}
      />,
    )
    expect(html).toContain('<polyline')
    expect(html).toContain('reference-line')
    expect(html).toContain('Диаметр, м')
    expect(html).toContain('Запас')
    expect((html.match(/<circle/g) ?? []).length).toBe(3)
  })

  it('renders an empty chart message instead of crashing', () => {
    expect(renderToString(<Chart xLabel="x" yLabel="y" series={[]} />)).toContain('Нет точек')
  })

  it('renders a chart whose values are all equal', () => {
    const html = renderToString(
      <Chart xLabel="x" yLabel="y" series={[{ name: 'a', color: 'red', points: [{ x: 1, y: 5 }, { x: 2, y: 5 }] }]} />,
    )
    expect(html).toContain('<polyline')
    expect(html).not.toContain('NaN')
  })

  it('renders the analysis tools', () => {
    const html = renderToString(<Analysis buildRequest={() => toRequest(defaultForm)} />)
    for (const name of ['Перебор параметра', 'Сравнение ModCod', 'Подбор значения']) expect(html).toContain(name)
    expect(html).toContain('Построить')
  })

  it('renders the scenario manager and offers to update the open scenario', () => {
    const request = () => toRequest(defaultForm)
    const empty = renderToString(<Scenarios buildRequest={request} onLoad={noop} active={null} />)
    expect(empty).toContain('Сохранить как новый')
    expect(empty).not.toContain('Обновить «')
    const active = { id: 1, name: 'Москва', description: '', updated_at: '2026-10-09T12:00:00Z' }
    const open = renderToString(<Scenarios buildRequest={request} onLoad={noop} active={active} />)
    expect(open).toContain('Обновить «')
    expect(open).toContain('Москва')
  })

  it('opens on the budget page with the Uplink and Downlink tabs', () => {
    const html = renderToString(<App />)
    expect(html).toContain('Рассчитать бюджет')
    expect(html).toContain('Uplink')
    expect(html).toContain('Downlink')
    expect(html).toContain('Станция uplink')
  })

  it('renders the budget inputs without the removed weather fields', () => {
    const props = { form: defaultBudgetForm, update: noop }
    const uplink = renderToString(<BudgetUplinkInputs {...props} />)
    for (const text of ['Широта', 'Coupling loss', 'Antenna mispoint loss', 'Csat/ACIo', 'HPA C/IMo', 'Подобрать минимальную мощность']) {
      expect(uplink).toContain(text)
    }
    const downlink = renderToString(<BudgetDownlinkInputs {...props} />)
    for (const text of ['Шум антенны', 'Шум-фактор LNB', 'Csat/ASIo']) expect(downlink).toContain(text)
    expect(downlink).not.toContain('Климатическая зона')
    const general = renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />)
    for (const text of ['SFD reference', 'Output back-off total', 'Carrier spacing factor', 'Общая доступность', 'ITU-R P.837-7']) {
      expect(general).toContain(text)
    }
  })

  it('asks for the power value only when the mode is not "sized"', () => {
    const sized = renderToString(<BudgetUplinkInputs form={defaultBudgetForm} update={noop} />)
    expect(sized).not.toContain('EIRP несущей в ясную погоду')
    const eirp = renderToString(<BudgetUplinkInputs form={{ ...defaultBudgetForm, power_mode: 'eirp' }} update={noop} />)
    expect(eirp).toContain('EIRP несущей в ясную погоду')
    const hpa = renderToString(<BudgetUplinkInputs form={{ ...defaultBudgetForm, power_mode: 'hpa_power' }} update={noop} />)
    expect(hpa).toContain('Мощность HPA')
  })

  it('renders the whole SatMaster-style report from a real response', () => {
    const html = renderToString(<BudgetReportView response={budgetResponse as BudgetResponse} />).replaceAll('<!-- -->', '')
    for (const title of ['Calculations at Saturation', 'General Calculations', 'Uplink Calculation', 'Downlink Calculation', 'Totals per Carrier', 'EIRP Density Calculations', 'Earth Station Power Requirements', 'Space Segment Utilization']) {
      expect(html).toContain(title)
    }
    for (const label of ['Excess margin', 'Noise increase due to precipitation', 'Downlink degradation (DND)', 'Percentage transponder power used', 'Required HPA power']) {
      expect(html).toContain(label)
    }
    for (const column of ['Clear', 'Rain Up', 'Rain Dn']) expect(html).toContain(column)
    expect(html).toContain('Связь обеспечивается')
  })

  it('says so when the link does not work', () => {
    const failing = { ...(budgetResponse as BudgetResponse), link_works: false }
    expect(renderToString(<BudgetReportView response={failing} />)).toContain('не обеспечивается')
  })

  it('describes how the power was found', () => {
    const base = budgetResponse as BudgetResponse
    expect(renderToString(<BudgetReportView response={base} />)).toContain('подобраны автоматически')
    expect(renderToString(<BudgetReportView response={{ ...base, mode: 'eirp' }} />)).toContain('EIRP задан')
  })

  it('shows the budget page with an existing response', () => {
    const html = renderToString(
      <BudgetPage form={defaultBudgetForm} onFormChange={noop} response={budgetResponse as BudgetResponse} onResponse={noop} />,
    )
    expect(html).toContain('Скачать CSV')
    expect(html).toContain('Печать / PDF')
  })

  it('explains the automatic back-off fields', () => {
    const html = renderToString(<BudgetGeneralInputs form={defaultBudgetForm} update={noop} modems={[]} modcods={[]} />)
    expect(html).toContain('автоматически')
    expect(html).toContain('интермодуляции нет')
    const uplink = renderToString(<BudgetUplinkInputs form={defaultBudgetForm} update={noop} />)
    expect(uplink).toContain('Тип усилителя HPA')
    expect(uplink).toContain('по ModCod')
  })

  it('shows the automatic back-off and the rain XPD in the report', () => {
    const html = renderToString(<BudgetReportView response={budgetResponse as BudgetResponse} />).replaceAll('<!-- -->', '')
    expect(html).toContain('авто по ModCod')
    expect(html).toContain('XPD during rain')
  })

  it('offers the rate in three forms and the list of tasks', () => {
    const html = renderToString(<BudgetGeneralInputs form={defaultBudgetForm} update={noop} modems={[]} modcods={[]} />)
    for (const text of ['информационная скорость', 'символьная скорость', 'занимаемая полоса', 'Что подобрать', 'Диаметр антенны uplink', 'Максимальную скорость', 'Максимальную доступность']) {
      expect(html).toContain(text)
    }
  })

  it('labels the rate field by what is being entered', () => {
    const symbol = renderToString(
      <BudgetGeneralInputs form={{ ...defaultBudgetForm, rate_kind: 'symbol_rate' }} update={noop} modems={[]} modcods={[]} />,
    )
    expect(symbol).toContain('Символьная скорость')
    expect(symbol).toContain('Мбод')
  })

  it('warns when the chosen task lacks the uplink power', () => {
    const html = renderToString(
      <BudgetGeneralInputs form={{ ...defaultBudgetForm, solve_for: 'uplink_antenna_diameter' }} update={noop} modems={[]} modcods={[]} />,
    )
    expect(html).toContain('задайте мощность HPA')
  })

  it('says that the power will be found when it is the unknown', () => {
    const html = renderToString(<BudgetUplinkInputs form={{ ...defaultBudgetForm, solve_for: 'uplink_power' }} update={noop} />)
    expect(html).toContain('Мощность будет подобрана')
  })

  it('shows the found value above the report', () => {
    const html = renderToString(<BudgetReportView response={budgetSolution as BudgetResponse} />).replaceAll('<!-- -->', '')
    expect(html).toContain('Минимальный диаметр антенны uplink')
    expect(html).toContain('0,985 м')
    expect(html).toContain('Запас при этом значении')
  })

  it('shows no solution block for a plain calculation', () => {
    const html = renderToString(<BudgetReportView response={budgetResponse as BudgetResponse} />)
    expect(html).not.toContain('Минимальный диаметр')
  })
})
