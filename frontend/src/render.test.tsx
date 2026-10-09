import { renderToString } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import App from './App'
import response from './fixtures/response.json'
import { defaultForm } from './form'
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
})
