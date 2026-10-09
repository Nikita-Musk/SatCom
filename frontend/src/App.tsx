import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { calculateLinkBudget, fetchModCods, fetchModems } from './api'
import { CoordinateField, NumberField, SelectField } from './Field'
import { defaultForm, toRequest, type FormState } from './form'
import { Results } from './Results'
import type { LinkBudgetResponse, ModCodInfo, ModemInfo } from './types'

export default function App() {
  const [form, setForm] = useState<FormState>(defaultForm)
  const [modcods, setModcods] = useState<ModCodInfo[]>([])
  const [modems, setModems] = useState<ModemInfo[]>([])
  const [result, setResult] = useState<LinkBudgetResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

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
          const sameModulation = list.find((m) => m.modulation === prev.modulation) ?? list[0]
          return sameModulation
            ? { ...prev, modulation: sameModulation.modulation, fec_rate: sameModulation.fec_rate }
            : prev
        })
      })
      .catch((e: Error) => setError(e.message))
  }, [form.modem_id])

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
        <p>Сквозной расчёт бюджета спутниковой линии: uplink + downlink, DVB-S2</p>
      </header>

      <form onSubmit={onSubmit}>
        <div className="grid">
          <fieldset className="card">
            <legend>Передатчик станции (uplink)</legend>
            <NumberField label="Мощность" unit="Вт" value={form.tx_power_w} onChange={set('tx_power_w')} />
            <NumberField label="Потери в тракте" unit="дБ" value={form.tx_losses_db} onChange={set('tx_losses_db')} />
            <NumberField label="Диаметр антенны" unit="м" value={form.tx_diameter_m} onChange={set('tx_diameter_m')} />
            <NumberField label="КПД антенны" unit="0–1" value={form.tx_efficiency} onChange={set('tx_efficiency')} />
          </fieldset>

          <fieldset className="card">
            <legend>Приёмник станции (downlink)</legend>
            <NumberField label="Диаметр антенны" unit="м" value={form.rx_diameter_m} onChange={set('rx_diameter_m')} />
            <NumberField label="КПД антенны" unit="0–1" value={form.rx_efficiency} onChange={set('rx_efficiency')} />
            <NumberField label="Шум-фактор LNB" unit="дБ" value={form.noise_figure_db} onChange={set('noise_figure_db')} />
            <NumberField label="Потери в фидере" unit="дБ" value={form.line_loss_db} onChange={set('line_loss_db')} />
            <NumberField label="Шумовая температура антенны" unit="К" value={form.antenna_noise_temp_k} onChange={set('antenna_noise_temp_k')} />
          </fieldset>

          <fieldset className="card">
            <legend>Спутник</legend>
            <CoordinateField label="Долгота позиции" axis="lon" value={form.sat_longitude} onChange={set('sat_longitude')} />
            <NumberField label="EIRP в точке станции (downlink)" unit="дБВт" value={form.sat_eirp_dbw} onChange={set('sat_eirp_dbw')} hint="Из карты покрытия или вручную" />
            <NumberField label="G/T в точке станции (uplink)" unit="дБ/К" value={form.sat_g_over_t_db_k} onChange={set('sat_g_over_t_db_k')} hint="Из карты покрытия или вручную" />
          </fieldset>

          <fieldset className="card">
            <legend>Наземная станция</legend>
            <CoordinateField label="Широта" axis="lat" value={form.gs_latitude} onChange={set('gs_latitude')} />
            <CoordinateField label="Долгота" axis="lon" value={form.gs_longitude} onChange={set('gs_longitude')} />
            <NumberField label="Высота над уровнем моря" unit="м" value={form.gs_altitude_m} onChange={set('gs_altitude_m')} />
          </fieldset>

          <fieldset className="card">
            <legend>Распространение</legend>
            <NumberField label="Доступность" unit="%" value={form.availability_pct} onChange={set('availability_pct')} hint="95 – 99.999" />
            <label className="field">
              <span className="field-label">Поляризация</span>
              <select value={form.polarization_tilt_deg} onChange={(e) => set('polarization_tilt_deg')(e.target.value)}>
                <option value="45">Круговая</option>
                <option value="0">Линейная горизонтальная</option>
                <option value="90">Линейная вертикальная</option>
              </select>
            </label>
            <NumberField label="Интенсивность дождя R0.01 (вручную)" unit="мм/ч" value={form.rain_rate_001} onChange={set('rain_rate_001')} hint="Пусто — по картам ITU-R P.837 для координат станции" />
            <NumberField label="Угол места (вручную)" unit="°" value={form.elevation_deg} onChange={set('elevation_deg')} hint="Пусто — считается автоматически" />
            <NumberField label="Наклонная дальность (вручную)" unit="км" value={form.slant_range_km} onChange={set('slant_range_km')} hint="Нужны оба поля, иначе авто" />
          </fieldset>

          <fieldset className="card">
            <legend>Параметры линии</legend>
            <NumberField label="Частота uplink" unit="ГГц" value={form.uplink_frequency_ghz} onChange={set('uplink_frequency_ghz')} />
            <NumberField label="Частота downlink" unit="ГГц" value={form.downlink_frequency_ghz} onChange={set('downlink_frequency_ghz')} />
            <NumberField label="Полоса" unit="МГц" value={form.bandwidth_mhz} onChange={set('bandwidth_mhz')} />
            <label className="field">
              <span className="field-label">Модем</span>
              <select value={form.modem_id} onChange={(e) => set('modem_id')(e.target.value)}>
                <option value="">Стандарт DVB-S2 (идеальные пороги)</option>
                {modems.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
              <span className="hint">Пороги и набор ModCod берутся у выбранного модема</span>
            </label>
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
