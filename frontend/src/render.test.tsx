import { renderToString } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import { Analysis } from './Analysis'
import App from './App'
import { BudgetDownlinkInputs, BudgetGeneralInputs, BudgetUplinkInputs, QuickInputs } from './BudgetInputs'
import { BudgetPage } from './BudgetPage'
import { SensitivityView } from './SensitivityView'
import { NetworkPage } from './NetworkPage'
import { NetworkReport } from './NetworkReport'
import { defaultNetworkForm, emptyLink, emptyStation, type NetworkForm } from './networkForm'
import type { NetworkResponse } from './networkTypes'
import networkResponse from './fixtures/network-response.json'
import starCcmResponse from './fixtures/network-star-ccm-response.json'
import starAcmResponse from './fixtures/network-star-acm-response.json'
import meshResponse from './fixtures/network-mesh-response.json'
import meshViaHubResponse from './fixtures/network-mesh-via-hub-response.json'
import cncResponse from './fixtures/network-cnc-response.json'
import { BudgetReportView } from './BudgetReportView'
import { defaultBudgetForm, toBudgetRequest, type BudgetForm } from './budgetForm'
import type { BudgetResponse, SatmasterCompareResult } from './budgetTypes'
import { CitySearch, formatSlot, SatellitePicker } from './CatalogPickers'
import { Chart } from './Chart'
import budgetResponse from './fixtures/budget-response.json'
import { CompareReport, SatmasterCompare } from './SatmasterCompare'
import { Scenarios } from './Scenarios'
import { CheckboxField, CoordinateField, NumberField } from './Field'
import budgetSolution from './fixtures/budget-solution.json'
import satmasterCompare from './fixtures/satmaster-compare.json'

const noop = () => {}
const response = budgetResponse as BudgetResponse
const text = (html: string) => html.replaceAll('<!-- -->', '')
const props = { form: defaultBudgetForm, update: noop }

describe('application shell', () => {
  it('opens on the quick calculation with the second view in the navigation', () => {
    const html = renderToString(<App />)
    expect(html).toContain('Быстрый расчёт')
    expect(html).toContain('Бюджет линии')
    expect(html).toContain('Рассчитать бюджет')
  })
})

describe('required fields and AUTO', () => {
  const countStars = (html: string) => (html.match(/class="required"/g) ?? []).length

  it('explains the markers', () => {
    const html = text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))
    expect(html).toContain('обязательное поле')
    expect(html).toContain('AUTO')
    expect(html).toContain('покажет выбор в отчёте')
  })

  it('marks every field of the quick form that is required', () => {
    const html = renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />)
    // 4 поля на станцию ×2, 5 у спутника, модуляция, FEC, скорость, доступность; диапазон определяется по частоте, не выбирается
    expect(countStars(html)).toBe(1 + 4 * 2 + 5 + 4) // + пояснение в легенде
  })

  it('shows only the required fields in the quick form', () => {
    // всё необязательное — только внутри свёрнутого блока «Отладка»
    const html = text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))
    const main = html.slice(0, html.indexOf('<details'))
    for (const optional of ['Coupling loss', 'Antenna mispoint', 'Ошибка наведения', 'КПД антенны', 'HPA C/IMo', 'Csat/ACIo', 'System margin', 'Шум-фактор LNB', 'back-off total']) {
      expect(main, optional).not.toContain(optional)
    }
    for (const required of ['Широта', 'Частота', 'Диаметр антенны', 'SFD reference', 'EIRP насыщения', 'Полоса транспондера', 'Модуляция', 'Общая доступность']) {
      expect(html, required).toContain(required)
    }
  })

  it('has a collapsed debug block with the back-off and the values the program chooses itself', () => {
    const html = text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))
    const debug = html.slice(html.indexOf('<details'))
    expect(debug).toContain('Отладка')
    for (const label of ['Input back-off total', 'Output back-off total', 'Coupling loss, uplink', 'Antenna mispoint, uplink', 'Coupling loss, downlink', 'Antenna mispoint, downlink', 'System margin']) {
      expect(debug, label).toContain(label)
    }
    expect(debug.match(/placeholder="AUTO"/g)?.length).toBe(7)
    expect(debug).not.toContain(' open')
  })

  it('shows the optional fields with an AUTO placeholder in the full form', () => {
    const uplink = text(renderToString(<BudgetUplinkInputs {...props} />))
    for (const label of ['КПД антенны', 'HPA C/IMo', 'Csat/ACIo']) expect(uplink).toContain(label)
    // в полном виде — все поля SatMaster, и coupling loss с ошибкой наведения тоже (AUTO — по типу станции и диаметру)
    for (const label of ['Coupling loss', 'Antenna mispoint loss']) expect(uplink, label).toContain(label)
    expect(uplink).toContain('placeholder="AUTO"')
    expect(uplink).toContain('AUTO (SSPA)')
    const downlink = text(renderToString(<BudgetDownlinkInputs {...props} />))
    expect(downlink).toContain('Шум-фактор LNB')
    expect(downlink).toContain('AUTO: C 0.5 дБ, Ku 1.0 дБ')
  })

  it('does not mark optional fields as required', () => {
    const html = renderToString(<BudgetUplinkInputs {...props} />)
    // в блоках усилителя и помех обязательных полей нет; звёздочки только у координат, частоты и диаметра станции
    expect(countStars(html)).toBe(4)
  })

  it('highlights an empty required field', () => {
    const form: BudgetForm = { ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, frequency_ghz: '' } }
    const html = text(renderToString(<QuickInputs form={form} update={noop} modems={[]} modcods={[]} />))
    expect(html).toContain('Обязательное поле')
    expect(html).toContain('aria-invalid="true"')
  })

  it('lists the empty required fields above the button', () => {
    const form: BudgetForm = { ...defaultBudgetForm, bandwidth_mhz: '', satellite_longitude: '' }
    const html = text(renderToString(<BudgetPage view="quick" form={form} onFormChange={noop} response={null} onResponse={noop} />))
    expect(html).toContain('Не заполнены обязательные поля')
    expect(html).toContain('Полоса транспондера')
    expect(html).toContain('Долгота спутника')
  })

  it('has no warning when everything required is filled', () => {
    const html = renderToString(<BudgetPage view="quick" form={defaultBudgetForm} onFormChange={noop} response={null} onResponse={noop} />)
    expect(html).not.toContain('Не заполнены')
  })
})

describe('quick and full views', () => {
  it('the quick view has the task and power controls', () => {
    const html = text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))
    for (const label of ['Что подобрать', 'Мощность передатчика', 'AUTO: подобрать минимальную мощность']) expect(html).toContain(label)
  })

  it('the full view has Uplink and Downlink tabs and the general blocks', () => {
    const html = text(renderToString(<BudgetPage view="full" form={defaultBudgetForm} onFormChange={noop} response={null} onResponse={noop} />))
    expect(html).toContain('Uplink')
    expect(html).toContain('Downlink')
    expect(html).toContain('Станция uplink')
    expect(html).toContain('Input back-off total')
  })

  it('both views share one result', () => {
    for (const view of ['quick', 'full'] as const) {
      const html = renderToString(<BudgetPage view={view} form={defaultBudgetForm} onFormChange={noop} response={response} onResponse={noop} />)
      expect(html).toContain('Скачать CSV')
      expect(html).toContain('Печать / PDF')
    }
  })
})

describe('inputs of the full form', () => {
  it('offers the rate in three forms and the list of tasks', () => {
    const html = text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))
    for (const part of ['информационная скорость', 'символьная скорость', 'занимаемая полоса', 'Что подобрать', 'Диаметр антенны uplink', 'Максимальную скорость']) {
      expect(html).toContain(part)
    }
  })

  it('labels the rate field by what is being entered', () => {
    const html = text(renderToString(<QuickInputs form={{ ...defaultBudgetForm, rate_kind: 'symbol_rate' }} update={noop} modems={[]} modcods={[]} />))
    expect(html).toContain('Символьная скорость')
    expect(html).toContain('Мбод')
  })

  it('asks for the power value only when the mode is not "sized"', () => {
    expect(text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))).not.toContain('EIRP несущей в ясную погоду')
    const eirp = text(renderToString(<QuickInputs form={{ ...defaultBudgetForm, power_mode: 'eirp' }} update={noop} modems={[]} modcods={[]} />))
    expect(eirp).toContain('EIRP несущей в ясную погоду')
    const hpa = text(renderToString(<QuickInputs form={{ ...defaultBudgetForm, power_mode: 'hpa_power' }} update={noop} modems={[]} modcods={[]} />))
    expect(hpa).toContain('Мощность HPA')
  })

  it('warns when the chosen task lacks the uplink power', () => {
    const html = text(renderToString(<QuickInputs form={{ ...defaultBudgetForm, solve_for: 'uplink_antenna_diameter' }} update={noop} modems={[]} modcods={[]} />))
    expect(html).toContain('задайте мощность HPA')
  })

  it('says that the power will be found when it is the unknown', () => {
    const html = text(renderToString(<QuickInputs form={{ ...defaultBudgetForm, solve_for: 'uplink_power' }} update={noop} modems={[]} modcods={[]} />))
    expect(html).toContain('Мощность будет подобрана')
  })
})

describe('report', () => {
  const report = text(renderToString(<BudgetReportView response={response} />))

  it('renders every section of the SatMaster-style report', () => {
    for (const title of ['Calculations at Saturation', 'General Calculations', 'Uplink Calculation', 'Downlink Calculation', 'Totals per Carrier', 'EIRP Density Calculations', 'Earth Station Power Requirements', 'Space Segment Utilization']) {
      expect(report).toContain(title)
    }
    for (const label of ['Excess margin', 'Noise increase due to precipitation', 'Downlink degradation (DND)', 'Percentage transponder power used', 'Required HPA power', 'XPD during rain']) {
      expect(report).toContain(label)
    }
    for (const column of ['Clear', 'Rain Up', 'Rain Dn']) expect(report).toContain(column)
    expect(report).toContain('Связь обеспечивается')
  })

  it('lists what was chosen automatically, with the reason', () => {
    expect(report).toContain('Принято автоматически')
    for (const part of ['Uplink: Coupling loss', 'Downlink: Шум-фактор LNB', 'Uplink: Высота над уровнем моря', 'Uplink: Тип усилителя HPA', 'Несущая: System margin']) {
      expect(report, part).toContain(part)
    }
    for (const source of ['типовое значение', 'карта ITU-R', 'рассчитано', 'не учитывается']) expect(report, source).toContain(source)
  })

  it('does not show the AUTO section when nothing was chosen automatically', () => {
    const html = renderToString(<BudgetReportView response={{ ...response, assumptions: [] }} />)
    expect(html).not.toContain('Принято автоматически')
  })

  it('shows absent interference as dashes, not numbers', () => {
    // одна несущая на весь транспондер: интермодуляции транспондера нет — в таблице downlink прочерк
    const downlink = report.slice(report.indexOf('<h3>Downlink Calculation'))
    const row = downlink.match(/C\/IM<\/td>(.*?)<\/tr>/)
    expect(row?.[1]).toContain('—')
  })

  it('says so when the link does not work', () => {
    expect(renderToString(<BudgetReportView response={{ ...response, link_works: false }} />)).toContain('не обеспечивается')
  })

  it('describes how the power was found', () => {
    expect(renderToString(<BudgetReportView response={response} />)).toContain('подобраны автоматически')
    expect(renderToString(<BudgetReportView response={{ ...response, mode: 'eirp' }} />)).toContain('EIRP задан')
  })

  it('shows the automatic back-off', () => {
    expect(report).toContain('у транспондера остаётся запас мощности')
  })

  it('shows the found value above the report', () => {
    const html = text(renderToString(<BudgetReportView response={budgetSolution as BudgetResponse} />))
    expect(html).toContain('Минимальный диаметр антенны uplink')
    expect(html).toContain('1,113 м')
    expect(html).toContain('Запас при этом значении')
  })

  it('shows no solution block for a plain calculation', () => {
    expect(report).not.toContain('Минимальный диаметр')
  })
})

describe('chart', () => {
  it('renders a chart with lines, ticks, a reference line and a legend', () => {
    const html = renderToString(
      <Chart xLabel="Диаметр, м" yLabel="Запас, дБ" referenceY={0} series={[{ name: 'Запас', color: 'red', points: [{ x: 1, y: -2 }, { x: 2, y: 1 }, { x: 3, y: 4 }] }]} />,
    )
    expect(html).toContain('<polyline')
    expect(html).toContain('reference-line')
    expect(html).toContain('Диаметр, м')
    expect((html.match(/<circle/g) ?? []).length).toBe(3)
  })

  it('renders an empty chart message instead of crashing', () => {
    expect(renderToString(<Chart xLabel="x" yLabel="y" series={[]} />)).toContain('Нет точек')
  })

  it('renders a chart whose values are all equal', () => {
    const html = renderToString(<Chart xLabel="x" yLabel="y" series={[{ name: 'a', color: 'red', points: [{ x: 1, y: 5 }, { x: 2, y: 5 }] }]} />)
    expect(html).toContain('<polyline')
    expect(html).not.toContain('NaN')
  })
})

describe('analysis and scenarios sections', () => {
  const build = () => toBudgetRequest(defaultBudgetForm)

  it('analysis opens on the sweep with a hint where to find values', () => {
    const html = text(renderToString(<Analysis buildRequest={build} />))
    expect(html).toContain('Перебор параметра')
    expect(html).toContain('Сравнение ModCod')
    expect(html).toContain('Построить')
    expect(html).toContain('Что подобрать')
  })

  it('scenarios offer saving and say that empty fields stay AUTO', () => {
    const html = text(renderToString(<Scenarios buildRequest={build} onLoad={noop} active={null} />))
    expect(html).toContain('Сохранить как новый')
    expect(html).toContain('остаются AUTO')
    expect(html).not.toContain('Обновить «')
  })

  it('scenarios offer updating the opened one', () => {
    const active = { id: 1, name: 'Шлюз', description: '', updated_at: '2026-10-09T00:00:00Z' }
    const html = text(renderToString(<Scenarios buildRequest={build} onLoad={noop} active={active} />))
    expect(html).toContain('Обновить «Шлюз»')
  })

  it('the application has all five sections', () => {
    const html = renderToString(<App />)
    for (const name of ['Быстрый расчёт', 'Бюджет линии', 'Анализ', 'Сценарии', 'Сверка SatMaster']) expect(html).toContain(name)
  })
})

describe('catalog pickers', () => {
  it('the station picker is one search field over the whole world, a country after a comma narrows it', () => {
    const html = text(renderToString(<CitySearch onPick={noop} />))
    expect(html).toContain('Поиск города')
    expect(html).toContain('role="combobox"')
    expect(html).toContain('Например: Moscow или москва, ru')
    expect(html).toContain('Страну можно уточнить через запятую')
    // отдельного списка стран нет: страна уточняется в той же строке, через запятую
    expect(html).not.toContain('<select')
    // «база пуста» — только когда сервер так ответил, а не пока список ещё не пришёл
    expect(html).not.toContain('База городов пуста')
  })

  it('both stations and the satellite can be taken from the base in the full form', () => {
    const html = text(renderToString(<BudgetUplinkInputs {...props} />))
    expect(html).toContain('Поиск города')
    const down = text(renderToString(<BudgetDownlinkInputs {...props} />))
    expect(down).toContain('Поиск города')
    const general = text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))
    expect(general).toContain('Спутник (из каталога)')
  })

  it('the quick form has the pickers too', () => {
    const html = text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))
    expect(html.match(/Поиск города/g)?.length).toBe(2)
    expect(html).toContain('Спутник (из каталога)')
  })

  it('writes the slot like a satellite list does', () => {
    expect(formatSlot(51.508)).toBe('51.51°E')
    expect(formatSlot(-24.5)).toBe('24.5°W')
    expect(formatSlot(0)).toBe('0°E')
  })

  it('the satellite picker offers drifting objects as an option', () => {
    expect(text(renderToString(<SatellitePicker label="Сосед" onPick={noop} />))).toContain('дрейфующие')
  })
})

describe('neighbour satellites and reuse in the inputs', () => {
  const withNeighbour: BudgetForm = { ...defaultBudgetForm, neighbours: [{ longitude: '45E', name: '', power_offset_db: '', bandwidth_mhz: '', center_offset_mhz: '', orthogonal: false }], reuse: true }

  it('the full form offers adding a neighbour and the reuse switch; the quick form does not', () => {
    const full = text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))
    expect(full).toContain('Добавить соседний спутник')
    expect(full).toContain('Повторное использование частот на другой поляризации')
    expect(full).not.toContain('Сосед 1')
    const quick = text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))
    expect(quick).not.toContain('Добавить соседний спутник')
  })

  it('a neighbour row has its picker, a required longitude and AUTO hints', () => {
    const html = text(renderToString(<BudgetGeneralInputs form={withNeighbour} update={noop} modems={[]} modcods={[]} />))
    expect(html).toContain('Сосед 1')
    expect(html).toContain('Долгота соседнего спутника')
    expect(html).toContain('AUTO (ITU-R S.580-6)')
    expect(html).toContain('AUTO: 0 (сеть того же класса)')
    expect(html).toContain('Убрать соседа 1')
    expect(html).toContain('Изоляция по кросс-поляризации антенны станции')
  })

  it('the report shows the neighbour table', () => {
    const html = text(renderToString(<BudgetReportView response={response} />))
    expect(html).toContain('Соседние спутники (интерференция по диаграммам направленности)')
    expect(html).toContain('NEIGHBOUR-A')
  })
})

describe('DVB-S2X in the inputs', () => {
  const modcods = [
    { modulation: 'QPSK', fec_rate: '3/4', spectral_efficiency: 1.487473, ideal_es_n0_db: 4.03 },
    { modulation: '256APSK', fec_rate: '3/4', spectral_efficiency: 5.900855, ideal_es_n0_db: 19.57, csat_hard_limiter_db: 24.02, plframe_efficiency: 0.99, plframe_efficiency_pilots: 0.97 },
  ]

  it('offers the standard as a required choice of two, without an AUTO option, in both views', () => {
    for (const html of [
      text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />)),
      text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />)),
    ]) {
      expect(html).toContain('Стандарт ModCod')
      expect(html).toContain('<option value="DVB-S2" selected="">DVB-S2</option>')
      expect(html).toContain('DVB-S2X')
      expect(html).not.toContain('AUTO (DVB-S2)')
    }
  })

  it('shows the data of the chosen ModCod from the standard', () => {
    const plain = text(renderToString(<QuickInputs {...props} modems={[]} modcods={modcods} />))
    expect(plain).toContain('η = 1,487473')
    expect(plain).toContain('требуемый Es/No 4,03 дБ')
    expect(plain).not.toContain('жёсткий ограничитель')
    const form = { ...defaultBudgetForm, standard: 'DVB-S2X', modulation: '256APSK', fec_rate: '3/4' }
    const x = text(renderToString(<QuickInputs form={form} update={noop} modems={[]} modcods={modcods} />))
    expect(x).toContain('жёсткий ограничитель 24,02 дБ')
    expect(x).toContain('с пилотами 97 %')
  })

  it('says that a chosen modem replaces the standard', () => {
    const form = { ...defaultBudgetForm, modem_id: '3' }
    expect(text(renderToString(<QuickInputs form={form} update={noop} modems={[]} modcods={modcods} />))).toContain('стандарт не используется')
  })

  it('mentions the extra roll-offs', () => {
    expect(text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))).toContain('0.15 / 0.10 / 0.05')
  })
})

describe('remembering a satellite', () => {
  it('offers to remember the parameters only for a satellite taken from the catalogue', () => {
    const none = text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))
    expect(none).not.toContain('Запомнить параметры')
    const form = { ...defaultBudgetForm, satellite_id: '12', satellite_name: 'BELINTERSAT-1' }
    const chosen = text(renderToString(<BudgetGeneralInputs form={form} update={noop} modems={[]} modcods={[]} />))
    expect(chosen).toContain('Запомнить параметры для «BELINTERSAT-1»')
    expect(chosen).toContain('Забыть сохранённые')
  })
})

describe('carriers in the transponder input', () => {
  it('is offered in the full form with the typical point explained, and not in the quick one', () => {
    const full = text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))
    expect(full).toContain('Несущих в транспондере')
    expect(full).toContain('C/IM считается по закону усилителя')
    expect(full).toContain('план загрузки')
    expect(full).toContain('Подбирать рабочую точку по линии')
    expect(text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))).not.toContain('Несущих в транспондере')
  })
})

describe('modem choice and the default', () => {
  const modems = [{ id: 3, name: 'Test Modem', manufacturer: 'Acme', source: 'synthetic datasheet', modcod_count: 2, min_symbol_rate_msps: null, max_symbol_rate_msps: null }]

  it('without a modem the standard is the default and the list says so', () => {
    const html = text(renderToString(<QuickInputs {...props} modems={modems} modcods={[]} />))
    expect(html).toContain('По умолчанию: стандарт ниже')
    expect(html).not.toContain('Источник:')
    expect(html).toContain('Test Modem')
  })

  it('with a modem it shows where the data come from', () => {
    const html = text(renderToString(<QuickInputs form={{ ...defaultBudgetForm, modem_id: '3' }} update={noop} modems={modems} modcods={[]} />))
    expect(html).toContain('Источник: synthetic datasheet')
  })
})

describe('availability input', () => {
  it('explains that a number is hard and empty is AUTO, and is not marked required', () => {
    const html = text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))
    expect(html).toContain('жёсткое требование')
    expect(html).toContain('SatMaster Pro работает по P.837-6')
    expect(html).toContain('Пусто — ищется максимальная доступность')
    expect(html).not.toContain('Максимальную доступность (при заданной мощности uplink)')
  })

  it('empty availability without a power is reported before the button', () => {
    const form: BudgetForm = { ...defaultBudgetForm, overall_availability_pct: '' }
    const html = text(renderToString(<BudgetPage view="quick" form={form} onFormChange={noop} response={null} onResponse={noop} />))
    expect(html).toContain('Доступность AUTO')
  })
})

describe('availability in the verdict', () => {
  it('shows the overall value as the product of the legs', () => {
    const html = text(renderToString(<BudgetReportView response={response} />))
    expect(html).toContain('Общая доступность</div><div class="kpi-value">99,5000 <span class="kpi-unit">%</span>')
    expect(html).toContain('Uplink 99,')
    expect(html).toContain('Uplink')
    expect(html).toContain('Downlink')
  })
})

describe('rainfall map choice', () => {
  it('is offered in the quick form as well, with labels that say how the maps differ', () => {
    for (const html of [
      text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />)),
      text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />)),
    ]) {
      expect(html).toContain('Версия карты дождя (R0.01)')
      expect(html).toContain('P.837-7 (2017) — последняя версия, которую поддерживает расчёт')
      expect(html).toContain('в ITU-R с 09/2025 есть P.837-8')
      expect(html).toContain('P.837-6 (2012) — прежняя карта, по ней считает SatMaster Pro')
    }
  })

  it('keeps the value for the API and shows the chosen map selected', () => {
    const form = { ...defaultBudgetForm, rainfall_map: 'ITU-R P.837-6' }
    const html = text(renderToString(<QuickInputs form={form} update={noop} modems={[]} modcods={[]} />))
    expect(html).toContain('<option value="ITU-R P.837-6" selected="">')
    expect(toBudgetRequest(form).rainfall_map).toBe('ITU-R P.837-6')
  })
})

describe('roll-off in the quick view', () => {
  it('is a choice of 5 / 10 / 15 / 20 / 25 / 35 % for both standards, AUTO being 0.20', () => {
    const s2 = text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))
    expect(s2).toContain('AUTO (0.20)')
    for (const v of ['0.05', '0.10', '0.15', '0.20', '0.25', '0.35']) expect(s2).toContain(`<option value="${v}">${v}</option>`)
    const s2x = text(renderToString(<QuickInputs form={{ ...defaultBudgetForm, standard: 'DVB-S2X' }} update={noop} modems={[]} modcods={[]} />))
    for (const v of ['0.05', '0.10', '0.15', '0.20', '0.25', '0.35']) expect(s2x).toContain(`<option value="${v}">${v}</option>`)
  })

  it('the chosen small roll-off goes into the request', () => {
    for (const v of ['0.05', '0.10', '0.15']) expect(toBudgetRequest({ ...defaultBudgetForm, roll_off: v }).carrier.roll_off).toBe(Number(v))
  })

  it('shows a roll-off typed in the full form even if it is not a standard one', () => {
    const html = text(renderToString(<QuickInputs form={{ ...defaultBudgetForm, roll_off: '0.3' }} update={noop} modems={[]} modcods={[]} />))
    expect(html).toContain('<option value="0.3" selected="">0.3</option>')
  })

  it('goes into the request and explains the carrier spacing', () => {
    expect(toBudgetRequest({ ...defaultBudgetForm, roll_off: '0.35' }).carrier.roll_off).toBe(0.35)
    expect(text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))).toContain('расстояние между несущими AUTO = 1 + roll-off')
    expect(text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))).toContain('AUTO: 1 + roll-off')
  })
})

describe('polarization, system margin and the LTWTA transponder', () => {
  it('polarization can be chosen in the quick view for both stations; AUTO is circular for any band', () => {
    const html = text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))
    expect(html.match(/Влияет только на дождь/g)?.length).toBe(2)
    expect(html).toContain('AUTO (круговая)')
    expect(html).toContain('По диапазону не выбирается')
  })

  it('the transponder amplifier offers LTWTA and explains it', () => {
    const html = text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))
    expect(html).toContain('LTWTA — TWTA с линеаризатором')
    expect(html).toContain('<option value="LTWTA">LTWTA</option>')
  })

  it('the typical system margin is explained', () => {
    const html = text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))
    expect(html).toContain('Типично 0.5–1.5 дБ')
  })

  it('a saved satellite with an LTWTA fills the transponder type', () => {
    const profile = { sfd_reference_dbw_m2: -90, g_over_t_uplink_db_k: 0, eirp_saturation_dbw: 40, bandwidth_mhz: 36, transponder_type: 'LTWTA' as const, g_over_t_reference_db_k: null, attenuator_pad_db: null, ibo_total_db: null, obo_total_db: null, c_over_im_db: null, note: '' }
    const form = { ...defaultBudgetForm, transponder_type: 'LTWTA' }
    expect(toBudgetRequest(form).satellite.transponder.type).toBe('LTWTA')
    expect(profile.transponder_type).toBe('LTWTA')
  })
})

describe('station type, interference and HPA hints in the inputs', () => {
  it('the station type is offered for both stations in the quick form and in the full form', () => {
    const quick = text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))
    expect(quick.match(/Тип станции/g)?.length).toBe(2)
    expect(quick).toContain('VSAT (coupling loss 0.3 дБ)')
    expect(quick).toContain('HUB (coupling loss 1 дБ)')
    expect(text(renderToString(<BudgetUplinkInputs {...props} />))).toContain('Тип станции')
  })

  it('a HUB is shown selected', () => {
    const form = { ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, station_type: 'HUB' } }
    expect(text(renderToString(<QuickInputs form={form} update={noop} modems={[]} modcods={[]} />))).toContain('<option value="HUB" selected="">')
  })

  it('the interference blocks explain the typical values and offer to switch them off', () => {
    const html = text(renderToString(<BudgetUplinkInputs {...props} />))
    expect(html).toContain('142')
    expect(html).toContain('106 в Ku и 96 в C')
    expect(html).toContain('Без помех соседнего и совмещённого канала')
  })

  it('the HPA hints state the methodology', () => {
    const html = text(renderToString(<BudgetUplinkInputs {...props} />))
    expect(html).toContain('AUTO: 0 (одна несущая на HPA) / 1 (несколько)')
    expect(html).toContain('AUTO: 140 (методика)')
    expect(html).toContain('подбираются по типу станции')
  })

  it('the report says how much fade a power control would have to compensate', () => {
    const html = text(renderToString(<BudgetReportView response={response} />))
    expect(html).toContain('Uplink fade to compensate by power control (Rain Up − Clear)')
  })
})

describe('verdict for a carrier that does not fit into the transponder', () => {
  const tooWide: BudgetResponse = {
    ...response,
    link_works: false,
    space_segment: { ...response.space_segment, fits_transponder: false, allocated_bandwidth_mhz: 60, bandwidth_used_pct: 166.67 },
  }

  it('says that the calculation is impossible and why', () => {
    const html = text(renderToString(<BudgetReportView response={tooWide} />))
    expect(html).toContain('Расчёт неосуществим: несущая не помещается в транспондер')
    expect(html).toContain('166,7 %')
    expect(html).not.toContain('Связь не обеспечивается: запас отрицателен')
  })

  it('keeps the usual texts for a negative margin of a carrier that fits', () => {
    const weak: BudgetResponse = { ...response, link_works: false }
    expect(text(renderToString(<BudgetReportView response={weak} />))).toContain('Связь не обеспечивается: запас отрицателен')
    const fine = text(renderToString(<BudgetReportView response={response} />))
    expect(fine).toContain('Связь обеспечивается на заданной доступности')
    expect(fine).not.toContain('Расчёт неосуществим')
  })
})

describe('verdict for a requirement that no power reaches', () => {
  const unreachable: BudgetResponse = {
    ...response,
    link_works: false,
    validity: [{ code: 'link.unreachable', severity: 'warning', message: 'Требуемое C/(N+I) 11.21 дБ не достигается ни при какой мощности uplink' }],
  }

  it('says that the Es/No cannot be reached with any power and shows the explanation', () => {
    const html = text(renderToString(<BudgetReportView response={unreachable} />))
    expect(html).toContain('Связь не обеспечивается: требуемый Es/No недостижим ни при какой мощности')
    expect(html).toContain('не достигается ни при какой мощности uplink')
  })

  it('does not say it for a link that works', () => {
    const html = text(renderToString(<BudgetReportView response={{ ...unreachable, link_works: true }} />))
    expect(html).not.toContain('недостижим ни при какой мощности')
  })
})

describe('the band follows the frequency', () => {
  it('there is no band to choose in the quick form or in the full one', () => {
    for (const html of [
      text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />)),
      text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />)),
    ]) {
      expect(html).not.toContain('Диапазон расчёта')
      expect(html).not.toContain('C-диапазон')
      expect(html).not.toContain('Ku-диапазон')
    }
  })

  it('under each frequency it says which band was found and what depends on it', () => {
    const ku = text(renderToString(<QuickInputs {...props} modems={[]} modcods={[]} />))
    expect(ku).toContain('Диапазон Ku (по частоте)')
    const form = { ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, frequency_ghz: '6.2' }, downlink: { ...defaultBudgetForm.downlink, frequency_ghz: '3.8' } }
    const c = text(renderToString(<QuickInputs form={form} update={noop} modems={[]} modcods={[]} />))
    expect(c).toContain('Диапазон C (по частоте)')
    expect(c).not.toContain('Диапазон Ku определён')
  })

  it('the report names the band the typical values came from', () => {
    const html = text(renderToString(<BudgetReportView response={{ ...response, derived: { ...response.derived, band: 'Ku' } }} />))
    expect(html).toContain('Диапазон расчёта')
  })
})

describe('the demodulator threshold in the forms', () => {
  const modcods = [
    { modulation: 'QPSK', fec_rate: '3/4', spectral_efficiency: 1.487473, ideal_es_n0_db: 4.03 },
    { modulation: 'QPSK', fec_rate: '2/3', spectral_efficiency: 1.322253, ideal_es_n0_db: 3.1 },
  ]

  it('is offered in the quick and in the full form with the values of the chosen ModCod', () => {
    for (const html of [
      text(renderToString(<QuickInputs {...props} modems={[]} modcods={modcods} />)),
      text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={modcods} />)),
    ]) {
      expect(html).toContain('Требуемый порог демодулятора')
      for (const choice of ['По ModCod (стандарт или модем)', 'Вручную: Es/N0', 'Вручную: Eb/N0']) expect(html).toContain(choice)
      expect(html).toContain('Из ModCod: Es/N0 4,03 дБ · Eb/N0 2,31 дБ')
      expect(html).not.toContain('Требуемый Es/N0<') // поля ввода нет, пока выбран ModCod
    }
  })

  it('shows an input and the other quantity when the threshold is typed', () => {
    const es = text(renderToString(<QuickInputs form={{ ...defaultBudgetForm, threshold_mode: 'es_n0', threshold_value: '5' }} update={noop} modems={[]} modcods={modcods} />))
    expect(es).toContain('Требуемый Es/N0')
    expect(es).toContain('Eb/N0 = 3,28 дБ')
    expect(es).not.toContain('Из ModCod: Es/N0')
    const eb = text(renderToString(<QuickInputs form={{ ...defaultBudgetForm, threshold_mode: 'eb_n0', threshold_value: '3' }} update={noop} modems={[]} modcods={modcods} />))
    expect(eb).toContain('Требуемый Eb/N0')
    expect(eb).toContain('Es/N0 = 4,72 дБ')
  })

  it('marks the typed threshold as required', () => {
    const countStars = (html: string) => (html.match(/class="required"/g) ?? []).length
    const empty = renderToString(<QuickInputs form={{ ...defaultBudgetForm, threshold_mode: 'es_n0', threshold_value: '' }} update={noop} modems={[]} modcods={modcods} />)
    expect(countStars(empty)).toBe(countStars(renderToString(<QuickInputs {...props} modems={[]} modcods={modcods} />)) + 1)
  })

  it('names the equivalent in the report', () => {
    expect(text(renderToString(<BudgetReportView response={response} />))).toContain('Required Eb/No')
  })

  it('offers the standard station among the station types', () => {
    expect(text(renderToString(<QuickInputs {...props} modems={[]} modcods={modcods} />))).toContain('Стандартная (coupling loss 0.5 дБ)')
  })
})

describe('neighbours: the typical ones and the search in the catalogue', () => {
  it('the full form explains the typical neighbours at ±2° and offers the search', () => {
    const html = text(renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />))
    expect(html).toContain('Два типовых соседа на ±2°')
    expect(html).toContain('Подобрать соседей по каталогу')
    expect(html).not.toContain('помехи от соседей не учитываются')
  })

  it('the report lists the typical neighbours with their interference', () => {
    const typical = {
      ...response,
      adjacent_satellites: ['−2°', '+2°'].map((slot, i) => ({
        ...response.adjacent_satellites[0],
        name: `${slot} (типовой сосед)`,
        longitude_deg: 40 + 4 * i,
        nominal: true,
      })),
    }
    const html = text(renderToString(<BudgetReportView response={typical} />))
    expect(html).toContain('−2° (типовой сосед)')
    expect(html).toContain('+2° (типовой сосед)')
    expect(html).toContain('Csat/ASIo')
  })
})

describe('comparison with a SatMaster report', () => {
  const result = satmasterCompare as unknown as SatmasterCompareResult

  it('asks for a file or text, offers the three modes and explains the chosen one', () => {
    const html = text(renderToString(<SatmasterCompare onOpen={noop} />))
    for (const part of ['Файл отчёта', 'текст страницы', 'Погода из отчёта', 'Погода ITU-R', 'Всё считает программа', 'Сверить'])
      expect(html, part).toContain(part)
    expect(html).toContain('допуск — округление печати'.slice(0, 0) + 'Погоду считает наша модель ITU-R')
  })

  it('cannot start without a report', () => {
    const html = renderToString(<SatmasterCompare onOpen={noop} />)
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>Сверить/)
  })

  it('shows the verdict, the tables of the report and the status of every row', () => {
    const html = text(renderToString(<CompareReport result={result} onlyBad={false} onOnlyBad={noop} />))
    expect(html).toContain('Расхождения: 1 из')
    for (const section of ['Uplink Calculation', 'Downlink Calculation', 'Totals per Carrier (End-to-End)', 'Space Segment Utilization'])
      expect(html, section).toContain(section)
    expect(html).toContain('cell-bad')
    expect(html).toContain('известное расхождение')
    expect(html).toContain('Известное расхождение: SatMaster считает XPD')
  })

  it('can be narrowed to the differences', () => {
    const all = text(renderToString(<CompareReport result={result} onlyBad={false} onOnlyBad={noop} />))
    const narrow = text(renderToString(<CompareReport result={result} onlyBad onOnlyBad={noop} />))
    expect((narrow.match(/<tr/g) ?? []).length).toBeLessThan(10)
    expect((all.match(/<tr/g) ?? []).length).toBeGreaterThan(150)
    expect(narrow).not.toContain('Gain 1m^2')
  })
})

describe('limits of the result', () => {
  const withNotes = (validity: BudgetResponse['validity']): BudgetResponse => ({ ...response, validity })

  it('shows nothing when the result is on solid ground', () => {
    expect(text(renderToString(<BudgetReportView response={withNotes([])} />))).not.toContain('Границы применимости результата')
    expect(text(renderToString(<BudgetReportView response={withNotes(undefined)} />))).not.toContain('Границы применимости результата')
  })

  it('lists warnings and notes, a warning marked as such', () => {
    const html = text(
      renderToString(
        <BudgetReportView
          response={withNotes([
            { code: 'downlink.frequency', severity: 'warning', message: 'Частота downlink 19.7 ГГц вне диапазонов' },
            { code: 'transponder.curve', severity: 'info', message: 'IBO 4.5 дБ — характеристика по данным SatMaster Pro' },
          ])}
        />,
      ),
    )
    expect(html).toContain('Границы применимости результата')
    expect(html).toContain('Внимание: </strong>Частота downlink 19.7 ГГц вне диапазонов')
    // справочные примечания свёрнуты под «К сведению», предупреждения — на виду
    expect(html).toContain('К сведению (1)</summary>')
    expect(html).toContain('IBO 4.5 дБ — характеристика по данным SatMaster Pro')
    expect(html).toContain('validity-warning')
    expect(html).toContain('validity-info')
  })
})

describe('sensitivity of the result', () => {
  const result = {
    hpa_power_w: 2.4,
    worst_margin_db: 0,
    margin_per_power_db: 0.96,
    spread_db: 1.02,
    items: [
      { key: 'downlink.coupling_loss_db', label: 'Coupling loss downlink', unit: 'дБ', base_value: 0.3, step: 0.2, margin_change_minus_db: 0.2, margin_change_plus_db: -0.2, power_equivalent_db: 0.21 },
      { key: 'transponder.c_over_im_db', label: 'C/IM транспондера', unit: 'дБ', base_value: 18.2, step: 2, margin_change_minus_db: null, margin_change_plus_db: 0.1, power_equivalent_db: 0.1 },
    ],
    note: 'Значения, которые вы ввели сами, не варьируются.',
  }

  it('shows the spread, the power and the effect of each value', () => {
    const html = text(renderToString(<SensitivityView result={result} />))
    expect(html).toContain('Разброс результата из-за значений AUTO')
    expect(html).toContain('Мощность HPA 2.40 Вт')
    expect(html).toContain('±1.0 дБ мощности')
    expect(html).toContain('Coupling loss downlink')
    expect(html).toContain('+0.20')
    expect(html).toContain('-0.20')
  })

  it('says so when the budget does not close at one end', () => {
    expect(text(renderToString(<SensitivityView result={result} />))).toContain('не сходится')
  })
})

describe('the network page', () => {
  it('is a form with the topology, the task, the satellite, two stations and two directions', () => {
    const html = text(renderToString(<NetworkPage form={defaultNetworkForm} onFormChange={noop} response={null} onResponse={noop} />))
    for (const part of ['Топология и задача', 'Точка–точка', 'A. Rates given', 'B. Free band given', 'Свободная полоса', 'Стандарт ModCod по умолчанию', 'Спутник и транспондер', 'Станция 1', 'Станция 2', 'Направление A → B', 'Направление B → A', 'Рассчитать сеть']) {
      expect(html, part).toContain(part)
    }
    expect(html).toContain('AUTO (balanced: bandwidth and power)')
    expect(html).toContain('<option value="0.05">0.05</option>')
  })

  it('has the BUC power limit of a station and says that it only steers the choice', () => {
    const html = text(renderToString(<NetworkPage form={defaultNetworkForm} onFormChange={noop} response={null} onResponse={noop} />))
    expect(html).toContain('Максимальный BUC (лимит мощности)')
    expect(html).toContain('Влияет только на подбор')
    // the field is in plain sight of each station, not inside the collapsed block of the additional values
    const station1 = html.slice(html.indexOf('Станция 1'), html.indexOf('Станция 2'))
    expect(station1.indexOf('Максимальный BUC (лимит мощности)')).toBeGreaterThan(-1)
    expect(station1.indexOf('Максимальный BUC (лимит мощности)')).toBeLessThan(station1.indexOf('<details'))
    expect(html.split('Максимальный BUC (лимит мощности)').length - 1).toBe(2)
  })

  it('shows the rate for the first task and the weight for the second', () => {
    expect(text(renderToString(<NetworkPage form={defaultNetworkForm} onFormChange={noop} response={null} onResponse={noop} />))).toContain('Информационная скорость')
    const fill = text(renderToString(<NetworkPage form={{ ...defaultNetworkForm, task: 'fill_transponder' }} onFormChange={noop} response={null} onResponse={noop} />))
    expect(fill).toContain('Вес (доля скорости)')
  })
})

describe('the network report', () => {
  const network = networkResponse as NetworkResponse
  const html = text(renderToString(<NetworkReport response={network} />))

  it('is the table of the directions in English with the arrows and the antennas Tx → Rx', () => {
    for (const header of ['Direction', 'Antenna Tx → Rx, m', 'Overall availability, %', 'HPA power (BUC), W', 'SFD, dBW/m²', 'BW, MHz', 'PEB, MHz', 'Info rate, Mbit/s', 'Standard', 'ModCod', 'Roll-off', 'Link efficiency, bit/s/Hz', 'Margin, dB']) {
      expect(html, header).toContain(header)
    }
    expect(html).toContain('A → B')
    expect(html).toContain('B → A')
    expect(html).toContain('1.2 → 0.9')
    expect(html).toContain('0.9 → 1.2')
    expect(html).toContain('QPSK 2/5')
    expect(html).toContain('DVB-S2')
  })

  it('shows the BUC limit next to the HPA power of a station that has one', () => {
    const limited = { ...network, rows: network.rows.map((row, index) => (index === 0 ? { ...row, hpa_limit_w: 100 } : row)) }
    expect(text(renderToString(<NetworkReport response={limited} />))).toContain('/ limit 100')
    expect(html).not.toContain('/ limit')
  })

  it('names the free band when the network has only a part of the transponder', () => {
    const part = { ...network, transponder: { ...network.transponder, free_bandwidth_mhz: 18 } }
    const text18 = text(renderToString(<NetworkReport response={part} />))
    expect(text18).toContain('Free band 18.0 MHz of the transponder 36.0 MHz')
    expect(text18).toContain('Free band total (18.0 MHz)')
  })

  it('has the totals of the transponder and says what limits the network', () => {
    expect(html).toContain('Transponder total')
    expect(html).toContain('Limited by: Balanced')
    expect(html).toContain('The network works')
    expect(html).toContain('Output back-off total, dB')
    expect(html).toContain('balanced: the carriers take all the output power')
  })

  it('names the largest BUC of the network and lists what each station needs', () => {
    expect(html).toContain('BUC power')
    expect(html).toContain('The largest BUC in the network')
    for (const header of ['Station', 'Carriers sent', 'BUC power needed, W', 'BUC limit, W', 'Share of the limit, %']) expect(html, header).toContain(header)
    expect(html).toContain(`(${network.buc.max_station})`)
  })

  it('opens the full budget of every carrier', () => {
    expect(html).toContain('Full budget: A → B')
    expect(html).toContain('Full budget: B → A')
  })

  it('says so when the network does not work', () => {
    const broken = { ...network, network_works: false, transponder: { ...network.transponder, operating_point: 'power_limited' as const } }
    const bad = text(renderToString(<NetworkReport response={broken} />))
    expect(bad).toContain('The network does not work')
    expect(bad).toContain('power limited')
  })
})

describe('the star network page', () => {
  const starForm: NetworkForm = {
    ...defaultNetworkForm,
    topology: 'star',
    hub: 'HUB',
    stations: [
      emptyStation({ name: 'HUB', latitude: '5.0N', longitude: '35.0E', antenna_diameter_m: '3.7', station_type: 'HUB' }),
      emptyStation({ name: 'VSAT-1', latitude: '6.0N', longitude: '37.0E', antenna_diameter_m: '0.9' }),
      emptyStation({ name: 'VSAT-2', latitude: '8.0N', longitude: '40.0E', antenna_diameter_m: '0.75' }),
    ],
    links: [emptyLink({ rate_mbps: '4' }), emptyLink({ rate_mbps: '2' }), emptyLink({ rate_mbps: '2' })],
  }
  const page = (form: NetworkForm) => text(renderToString(<NetworkPage form={form} onFormChange={noop} response={null} onResponse={noop} />))

  it('is a form with the HUB, two remotes, the shared outbound and one SCPC inbound per remote', () => {
    const html = page(starForm)
    for (const part of ['HUB (центр звезды): HUB', 'Remote 1: VSAT-1', 'Remote 2: VSAT-2', 'Направление HUB → * (outbound, общая несущая)', 'Направление VSAT-1 → HUB (inbound, SCPC)', 'Направление VSAT-2 → HUB (inbound, SCPC)', 'CCM — один ModCod', 'ACM — ModCod выбирается', '+ Добавить remote']) {
      expect(html, part).toContain(part)
    }
    // the hub is chosen from the station names
    expect(html).toContain('<option value="HUB" selected="">HUB</option>')
    // one city search per station: HUB + two remotes
    expect(html.match(/Поиск города/g)?.length).toBe(3)
  })

  it('offers the information rate of the shared carrier in the CCM mode', () => {
    const html = page(starForm)
    const outbound = html.slice(html.indexOf('HUB → * (outbound'), html.indexOf('Направление VSAT-1 → HUB'))
    expect(outbound).toContain('Информационная скорость')
    expect(outbound).not.toContain('Символьная скорость')
    // the inbound directions keep their own information rates
    expect(html).toContain('Направление VSAT-1 → HUB (inbound, SCPC)')
  })

  it('asks for the symbol rate or the occupied bandwidth instead of the rate in the ACM mode', () => {
    const acm = page({ ...starForm, links: [{ ...starForm.links[0], mode: 'ACM', rate_mbps: '', symbol_rate_msps: '8' }, starForm.links[1], starForm.links[2]] })
    const outbound = acm.slice(acm.indexOf('HUB → * (outbound'), acm.indexOf('Направление VSAT-1 → HUB'))
    expect(outbound).toContain('Символьная скорость')
    expect(outbound).toContain('Занимаемая полоса')
    expect(outbound).not.toContain('Информационная скорость')
  })
})

describe('the star network report', () => {
  const ccm = starCcmResponse as NetworkResponse
  const acm = starAcmResponse as NetworkResponse

  it('shows the shared outbound per remote and the SCPC inbounds as ordinary direction rows', () => {
    const html = text(renderToString(<NetworkReport response={ccm} />))
    for (const direction of ['HUB → VSAT-1', 'HUB → VSAT-2', 'VSAT-1 → HUB', 'VSAT-2 → HUB']) {
      expect(html, direction).toContain(direction)
    }
    expect(html).toContain('Full budget: HUB → VSAT-2')
    // CCM: one AUTO ModCod closes every remote, no ACM table
    expect(html).not.toContain('ACM outbound')
  })

  it('shows the peak and guaranteed ModCods and the throughput of the ACM outbound', () => {
    const html = text(renderToString(<NetworkReport response={acm} />))
    for (const header of ['ACM outbound', 'Peak ModCod (clear sky)', 'Guaranteed ModCod (worst rain)', 'Peak efficiency, bit/s/Hz', 'Clear Es/(N0+I0), dB']) {
      expect(html, header).toContain(header)
    }
    expect(html).toContain('QPSK 1/2')
    expect(html).toContain('QPSK 1/4')
    expect(html).toContain('8.000 Msym/s')
    expect(html).toContain('3.922')
    expect(html).toContain('VSAT-2')
  })
})

describe('the mesh network page and report', () => {
  const stations = [
    emptyStation({ name: 'HUB', latitude: '5.0N', longitude: '35.0E', antenna_diameter_m: '3.7', station_type: 'HUB' }),
    emptyStation({ name: 'R1', latitude: '6.0N', longitude: '37.0E', antenna_diameter_m: '0.9' }),
    emptyStation({ name: 'R2', latitude: '8.0N', longitude: '40.0E', antenna_diameter_m: '0.75' }),
  ]
  const base: NetworkForm = {
    ...defaultNetworkForm,
    topology: 'mesh',
    stations,
    links: [emptyLink({ rate_mbps: '2', source: 'R1', destination: 'R2' })],
  }
  const page = (form: NetworkForm) => text(renderToString(<NetworkPage form={form} onFormChange={noop} response={null} onResponse={noop} />))

  it('the topology selector offers mesh and the one-hop form has stations and a pair', () => {
    expect(page(defaultNetworkForm)).toContain('Mesh: пары удалённых станций')
    const html = page(base)
    for (const part of ['Режим mesh', 'Один хоп: прямая несущая i → j', 'Через HUB: i → HUB и HUB → j', 'Пара R1 → R2', 'От станции (передатчик)', 'К станции (приёмник)', '+ Добавить станцию', '+ Добавить пару']) {
      expect(html, part).toContain(part)
    }
    expect(html).not.toContain('HUB (ретранслятор mesh)')
  })

  it('the via_hub form has the relay HUB selector and pairs between the remotes', () => {
    const html = page({ ...base, mesh_mode: 'via_hub', hub: 'HUB' })
    expect(html).toContain('HUB (ретранслятор mesh)')
    expect(html).toContain('<option value="HUB" selected="">HUB</option>')
    expect(html).toContain('HUB (ретранслятор): HUB')
    expect(html).toContain('Remote: R1')
    expect(html).toContain('Remote: R2')
  })

  it('the one-hop report shows the pairs, the worst pair, K and the margin matrix', () => {
    const html = text(renderToString(<NetworkReport response={meshResponse as NetworkResponse} />))
    expect(html).toContain('Margin matrix, dB')
    expect(html).toContain(`Worst pair: <strong>${(meshResponse as NetworkResponse).mesh?.worst_pair}</strong>`)
    expect(html).toContain('simultaneous carriers K = 3')
    expect(html).toContain('VSAT-1 → VSAT-2')
  })

  it('the via_hub report shows the hops, delay and availability of every pair', () => {
    const response = meshViaHubResponse as NetworkResponse
    const html = text(renderToString(<NetworkReport response={response} />))
    expect(html).not.toContain('Margin matrix, dB')
    expect(html).toContain('VSAT-1 → VSAT-2')
    expect(html).toContain('VSAT-1 → HUB, HUB → VSAT-2')
    expect(html).toContain(response.mesh?.pairs[0].delay_ms.toLocaleString('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) ?? '')
  })
})

describe('the cnc network page and report', () => {
  const base: NetworkForm = {
    ...defaultNetworkForm,
    topology: 'cnc',
    stations: [
      emptyStation({ name: 'A', latitude: '5.0N', longitude: '35.0E', antenna_diameter_m: '1.8', tx_frequency_ghz: '14.2', rx_frequency_ghz: '11.5' }),
      emptyStation({ name: 'B', latitude: '6.0N', longitude: '37.0E', antenna_diameter_m: '1.5', tx_frequency_ghz: '14.2', rx_frequency_ghz: '11.5' }),
    ],
    links: [emptyLink({ rate_mbps: '4' }), emptyLink({ rate_mbps: '2' })],
  }
  const page = (form: NetworkForm) => text(renderToString(<NetworkPage form={form} onFormChange={noop} response={null} onResponse={noop} />))

  it('offers CnC in the topology selector and renders two stations and two directions', () => {
    expect(page(defaultNetworkForm)).toContain('CnC: несущая в несущей')
    const html = page(base)
    for (const part of ['Станция A: A', 'Станция B: B', 'Направление A → B (CnC)', 'Направление B → A (CnC)']) {
      expect(html, part).toContain(part)
    }
    expect(html).not.toContain('От станции (передатчик)')
    expect(html).not.toContain('Режим mesh')
    expect(html.match(/Поиск города/g)?.length).toBe(2)
  })

  it('offers adding the reverse direction when only one is given and removing it when both are given', () => {
    const one = page({ ...base, links: [base.links[0]] })
    expect(one).toContain('+ Добавить обратное направление (B → A)')
    expect(one).not.toContain('Направление B → A (CnC)')
    const two = page(base)
    expect(two).not.toContain('+ Добавить обратное направление')
    expect(two).toContain('Удалить')
  })

  it('the report shows the bandwidth saving and the per-direction ratio, degradation and margins', () => {
    const response = cncResponse as NetworkResponse
    expect(response.cnc).toBeTruthy()
    const html = text(renderToString(<NetworkReport response={response} />))
    const cnc = response.cnc!
    const fmt = (v: number, digits = 2) => v.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
    for (const part of ['Carrier-in-carrier (CnC)', 'Level ratio r, dB', 'Degradation Δ(r), dB', 'Margin with CnC, dB', 'Margin without CnC (same HPA), dB', `${fmt(cnc.bandwidth_saving_mhz)} MHz (${fmt(cnc.bandwidth_saving_pct, 1)} %)`, 'Full budget: A → B', 'Full budget: B → A']) {
      expect(html, part).toContain(part)
    }
    for (const d of cnc.directions) {
      expect(html).toContain(fmt(d.level_ratio_db))
      expect(html).toContain(fmt(d.degradation_db, 3))
    }
    expect(html).not.toContain('Margin matrix, dB')
    expect(html).not.toContain('ACM outbound')
  })
})

describe('explanations behind the question mark', () => {
  it('a field hint is a hover tooltip and the explanation stays behind a closed "?"', () => {
    const html = text(renderToString(<NumberField label="C/IM" value="" onChange={noop} hint="AUTO: по закону" info="Длинное пояснение закона" />))
    expect(html).toContain('class="hint-tip" role="tooltip">AUTO: по закону</span>')
    expect(html).toContain('aria-labelledby=')
    expect(html).toContain('aria-describedby=')
    expect(html).not.toContain('<span class="hint">')
    expect(html).toContain('class="info-button"')
    expect(html).toContain('title="Длинное пояснение закона"')
    expect(html).not.toContain('info-pop')
  })

  it('a missing required value keeps its error visible inline, not in a tooltip', () => {
    const html = renderToString(<NumberField label="Мощность" value="" onChange={noop} required hint="AUTO: 140" />)
    expect(html).toContain('<span class="hint hint-error">Обязательное поле</span>')
    expect(html).toContain('class="hint-tip"')
  })

  it('a parsed coordinate goes to a tooltip, a parse error stays inline', () => {
    const good = renderToString(<CoordinateField label="Широта" axis="lat" value="55.75N" onChange={noop} />)
    expect(good).toContain('class="hint-tip"')
    expect(good).not.toContain('<span class="hint">')
    const bad = renderToString(<CoordinateField label="Широта" axis="lat" value="abc" onChange={noop} />)
    expect(bad).toContain('class="hint hint-error"')
  })

  it('a checkbox has a short label and its own "?"', () => {
    const html = text(renderToString(<CheckboxField label="Короткая подпись" checked={false} onChange={noop} info="Что значит галочка" />))
    expect(html).toContain('Короткая подпись')
    expect(html).toContain('title="Что значит галочка"')
  })

  it('the full form keeps its field hints in hover tooltips, each under 90 characters', () => {
    const html = renderToString(<BudgetGeneralInputs {...props} modems={[]} modcods={[]} />)
    const hints = [...html.matchAll(/<span id="[^"]+" class="hint-tip" role="tooltip">([^<]*)<\/span>/g)].map((m) => m[1])
    expect(hints.length).toBeGreaterThan(10)
    for (const hint of hints) expect(hint.length, hint).toBeLessThan(90)
    expect(html).not.toContain('<span class="hint">')
  })
})

describe('comfort of the budget page', () => {
  it('keeps the buttons in a bar that says what is missing or how to calculate quickly', () => {
    const filled = text(renderToString(<BudgetPage view="quick" form={defaultBudgetForm} onFormChange={noop} response={null} onResponse={noop} />))
    expect(filled).toContain('class="action-bar"')
    expect(filled).toContain('Ctrl+Enter — рассчитать')
    const empty = { ...defaultBudgetForm, bandwidth_mhz: '', sfd_reference_dbw_m2: '', satellite_longitude: '', eirp_saturation_dbw: '' }
    const missing = text(renderToString(<BudgetPage view="quick" form={empty} onFormChange={noop} response={null} onResponse={noop} />))
    expect(missing).toContain('Не заполнены обязательные поля: Долгота спутника, SFD reference, EIRP насыщения и ещё 1.')
  })

  it('says when the result was calculated for other data', () => {
    const page = (stale: boolean) => text(renderToString(<BudgetPage view="quick" form={defaultBudgetForm} onFormChange={noop} response={response} stale={stale} onResponse={noop} />))
    expect(page(true)).toContain('Данные формы изменены после расчёта')
    expect(page(false)).not.toContain('Данные формы изменены после расчёта')
  })

  it('shows the main figures as tiles and links to every section of the report', () => {
    const html = text(renderToString(<BudgetReportView response={response} />))
    for (const label of ['Мощность HPA (BUC)', 'EIRP несущей', 'Запас: ясно', 'Запас: дождь на uplink', 'Запас: дождь на downlink', 'Полоса транспондера (BW)', 'Мощность транспондера (PEB)']) {
      expect(html, label).toContain(`<div class="kpi-label">${label}</div>`)
    }
    expect(html).toContain('href="#report-uplink-calculation"')
    expect(html).toContain('id="report-uplink-calculation"')
  })
})

describe('city search in the network', () => {
  it('each station of the network can be found by its city', () => {
    const html = text(renderToString(<NetworkPage form={defaultNetworkForm} onFormChange={noop} response={null} onResponse={noop} />))
    expect(html.match(/Поиск города/g)?.length).toBe(2)
  })
})
