import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { calculateLinkBudget, fetchModCods } from './api'
import { NumberField, SelectField } from './Field'
import { CLIMATE_ZONES, defaultForm, toRequest, type FormState } from './form'
import { Results } from './Results'
import type { LinkBudgetResponse, ModCodInfo } from './types'

export default function App() {
  const [form, setForm] = useState<FormState>(defaultForm)
  const [modcods, setModcods] = useState<ModCodInfo[]>([])
  const [result, setResult] = useState<LinkBudgetResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    fetchModCods()
      .then(setModcods)
      .catch((e: Error) => setError(e.message))
  }, [])

  const set = (key: keyof FormState) => (value: string) =>
    setForm((prev) => ({ ...prev, [key]: value }))

  const modulations = useMemo(() => [...new Set(modcods.map((m) => m.modulation))], [modcods])
  const fecRates = useMemo(
    () => modcods.filter((m) => m.modulation === form.modulation).map((m) => m.fec_rate),
    [modcods, form.modulation],
  )

  // При смене модуляции FEC может оказаться недопустимым — подставляем первый доступный
  const setModulation = (modulation: string) => {
    const available = modcods.filter((m) => m.modulation === modulation).map((m) => m.fec_rate)
    setForm((prev) => ({
      ...prev,
      modulation,
      fec_rate: available.includes(prev.fec_rate) ? prev.fec_rate : (available[0] ?? prev.fec_rate),
    }))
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

  return (
    <main>
      <header>
        <h1>SatCom</h1>
        <p>Расчёт бюджета спутниковой линии (downlink, DVB-S2)</p>
      </header>

      <form onSubmit={onSubmit}>
        <div className="grid">
          <fieldset className="card">
            <legend>Передатчик (Tx)</legend>
            <NumberField label="Мощность" unit="Вт" value={form.tx_power_w} onChange={set('tx_power_w')} />
            <NumberField label="Потери в тракте" unit="дБ" value={form.tx_losses_db} onChange={set('tx_losses_db')} />
            <NumberField label="Диаметр антенны" unit="м" value={form.tx_diameter_m} onChange={set('tx_diameter_m')} />
            <NumberField label="КПД антенны" unit="0–1" value={form.tx_efficiency} onChange={set('tx_efficiency')} />
          </fieldset>

          <fieldset className="card">
            <legend>Приёмник (Rx)</legend>
            <NumberField label="Диаметр антенны" unit="м" value={form.rx_diameter_m} onChange={set('rx_diameter_m')} />
            <NumberField label="КПД антенны" unit="0–1" value={form.rx_efficiency} onChange={set('rx_efficiency')} />
            <NumberField label="Шум-фактор LNB" unit="дБ" value={form.noise_figure_db} onChange={set('noise_figure_db')} />
            <NumberField label="Потери в фидере" unit="дБ" value={form.line_loss_db} onChange={set('line_loss_db')} />
            <NumberField label="Шумовая температура антенны" unit="К" value={form.antenna_noise_temp_k} onChange={set('antenna_noise_temp_k')} />
          </fieldset>

          <fieldset className="card">
            <legend>Станция и спутник</legend>
            <NumberField label="Широта станции" unit="°" value={form.gs_latitude} onChange={set('gs_latitude')} />
            <NumberField label="Долгота станции" unit="°" value={form.gs_longitude} onChange={set('gs_longitude')} />
            <NumberField label="Высота станции" unit="м" value={form.gs_altitude_m} onChange={set('gs_altitude_m')} />
            <NumberField label="Долгота спутника" unit="°" value={form.sat_longitude} onChange={set('sat_longitude')} hint="Belintersat-1 — 51.5°" />
            <NumberField label="Высота орбиты" unit="км" value={form.sat_altitude_km} onChange={set('sat_altitude_km')} />
          </fieldset>

          <fieldset className="card">
            <legend>Распространение</legend>
            <NumberField label="Доступность" unit="%" value={form.availability_pct} onChange={set('availability_pct')} />
            <SelectField label="Климатическая зона (дождь)" value={form.climate_zone} options={CLIMATE_ZONES} onChange={set('climate_zone')} />
            <NumberField label="Угол места (вручную)" unit="°" value={form.elevation_deg} onChange={set('elevation_deg')} hint="Пусто — считается автоматически" />
            <NumberField label="Наклонная дальность (вручную)" unit="км" value={form.slant_range_km} onChange={set('slant_range_km')} hint="Нужны оба поля, иначе авто" />
          </fieldset>

          <fieldset className="card">
            <legend>Параметры линии</legend>
            <NumberField label="Частота" unit="ГГц" value={form.frequency_ghz} onChange={set('frequency_ghz')} />
            <NumberField label="Полоса" unit="МГц" value={form.bandwidth_mhz} onChange={set('bandwidth_mhz')} />
            <SelectField label="Модуляция" value={form.modulation} options={modulations.length ? modulations : [form.modulation]} onChange={setModulation} />
            <SelectField label="Код FEC" value={form.fec_rate} options={fecRates.length ? fecRates : [form.fec_rate]} onChange={set('fec_rate')} />
            <NumberField label="Roll-off" unit="0.05–0.35" value={form.roll_off} onChange={set('roll_off')} />
            <NumberField label="Запас на реализацию" unit="дБ" value={form.implementation_margin_db} onChange={set('implementation_margin_db')} />
          </fieldset>
        </div>

        <div className="actions">
          <button type="submit" disabled={loading}>
            {loading ? 'Считаю…' : 'Рассчитать'}
          </button>
          <button type="button" className="secondary" onClick={() => setForm(defaultForm)}>
            Сбросить
          </button>
        </div>
      </form>

      {error && <pre className="error">{error}</pre>}
      {result && <Results result={result} />}
    </main>
  )
}
