import { CheckboxField, CoordinateField, NumberField, SelectField } from './Field'
import { ANTENNA_PATTERNS, type AdjacentSatelliteRow, type FormState, type InterferenceRow, type StringField } from './form'
import type { ModCodInfo, ModemInfo } from './types'

export type SetField = <K extends keyof FormState>(key: K, value: FormState[K]) => void

interface InputProps {
  form: FormState
  set: SetField
}

/** Привязка строкового поля формы к value/onChange. */
function bind({ form, set }: InputProps, key: StringField) {
  return { value: form[key], onChange: (value: string) => set(key, value) }
}

interface GeneralProps extends InputProps {
  modems: ModemInfo[]
  modcods: ModCodInfo[]
}

/** Общие параметры: станция, спутник, сигнал. */
export function GeneralInputs({ form, set, modems, modcods }: GeneralProps) {
  const p = { form, set }
  const modulations = [...new Set(modcods.map((m) => m.modulation))]
  const fecRates = modcods.filter((m) => m.modulation === form.modulation).map((m) => m.fec_rate)

  // При смене модуляции FEC может оказаться недопустимым — подставляем первый доступный
  const setModulation = (modulation: string) => {
    const available = modcods.filter((m) => m.modulation === modulation).map((m) => m.fec_rate)
    set('modulation', modulation)
    if (!available.includes(form.fec_rate) && available[0]) set('fec_rate', available[0])
  }

  return (
    <div className="grid">
      <fieldset className="card">
        <legend>Станция и спутник</legend>
        <CoordinateField label="Широта станции" axis="lat" {...bind(p, 'gs_latitude')} />
        <CoordinateField label="Долгота станции" axis="lon" {...bind(p, 'gs_longitude')} />
        <NumberField label="Высота над уровнем моря" unit="м" {...bind(p, 'gs_altitude_m')} />
        <CoordinateField label="Долгота спутника" axis="lon" {...bind(p, 'sat_longitude')} />
        <NumberField label="Доступность" unit="%" hint="95 – 99.999. Погода берётся из карт ITU-R по координатам" {...bind(p, 'availability_pct')} />
        <label className="field">
          <span className="field-label">Поляризация</span>
          <select value={form.polarization_tilt_deg} onChange={(e) => set('polarization_tilt_deg', e.target.value)}>
            <option value="45">Круговая</option>
            <option value="0">Линейная горизонтальная</option>
            <option value="90">Линейная вертикальная</option>
          </select>
        </label>
      </fieldset>

      <fieldset className="card">
        <legend>Сигнал</legend>
        <NumberField label="Полоса" unit="МГц" {...bind(p, 'bandwidth_mhz')} />
        <label className="field">
          <span className="field-label">Модем</span>
          <select value={form.modem_id} onChange={(e) => set('modem_id', e.target.value)}>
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
        <SelectField label="Код FEC" value={form.fec_rate} options={fecRates.length ? fecRates : [form.fec_rate]} onChange={(v) => set('fec_rate', v)} />
        <NumberField label="Roll-off" unit="0.05–0.35" {...bind(p, 'roll_off')} />
        <NumberField label="Запас на реализацию" unit="дБ" {...bind(p, 'implementation_margin_db')} />
      </fieldset>
    </div>
  )
}

export function UplinkInputs({ form, set }: InputProps) {
  const p = { form, set }
  return (
    <div className="grid">
      <fieldset className="card">
        <legend>Передатчик станции</legend>
        <NumberField label="Частота" unit="ГГц" {...bind(p, 'uplink_frequency_ghz')} />
        <NumberField
          label={form.amplifier_enabled ? 'Насыщенная мощность усилителя' : 'Мощность передатчика'}
          unit="Вт"
          {...bind(p, 'tx_power_w')}
        />
        <CheckboxField label="Усилитель с back-off (TWTA / SSPA)" checked={form.amplifier_enabled} onChange={(v) => set('amplifier_enabled', v)} />
        {form.amplifier_enabled && (
          <>
            <SelectField label="Тип усилителя" value={form.amplifier_type} options={['TWTA', 'SSPA']} onChange={(v) => set('amplifier_type', v)} />
            <NumberField label="IBO" unit="дБ" hint="Пусто — рекомендованный для выбранного ModCod" {...bind(p, 'amplifier_ibo_db')} />
          </>
        )}
        <NumberField label="Потери в тракте" unit="дБ" {...bind(p, 'tx_losses_db')} />
      </fieldset>

      <fieldset className="card">
        <legend>Антенна станции</legend>
        <NumberField label="Диаметр" unit="м" {...bind(p, 'tx_diameter_m')} />
        <NumberField label="КПД" unit="0–1" {...bind(p, 'tx_efficiency')} />
        <NumberField label="Ошибка наведения" unit="°" {...bind(p, 'tx_pointing_error_deg')} />
        <NumberField label="Ошибка поляризации" unit="°" {...bind(p, 'tx_polarization_error_deg')} />
      </fieldset>

      <fieldset className="card">
        <legend>Спутник (приём)</legend>
        <NumberField label="G/T в точке станции" unit="дБ/К" hint="Из карты покрытия или вручную" {...bind(p, 'sat_g_over_t_db_k')} />
      </fieldset>
    </div>
  )
}

export function DownlinkInputs({ form, set }: InputProps) {
  const p = { form, set }
  return (
    <div className="grid">
      <fieldset className="card">
        <legend>Спутник (передача)</legend>
        <NumberField label="Частота" unit="ГГц" {...bind(p, 'downlink_frequency_ghz')} />
        <NumberField label="EIRP в точке станции" unit="дБВт" hint="Из карты покрытия или вручную" {...bind(p, 'sat_eirp_dbw')} />
      </fieldset>

      <fieldset className="card">
        <legend>Антенна станции</legend>
        <NumberField label="Диаметр" unit="м" {...bind(p, 'rx_diameter_m')} />
        <NumberField label="КПД" unit="0–1" {...bind(p, 'rx_efficiency')} />
        <NumberField label="Ошибка наведения" unit="°" {...bind(p, 'rx_pointing_error_deg')} />
        <NumberField label="Ошибка поляризации" unit="°" {...bind(p, 'rx_polarization_error_deg')} />
      </fieldset>

      <fieldset className="card">
        <legend>Приёмник станции</legend>
        <NumberField label="Шум-фактор LNB" unit="дБ" {...bind(p, 'noise_figure_db')} />
        <NumberField label="Потери в фидере" unit="дБ" {...bind(p, 'line_loss_db')} />
        <NumberField label="Шумовая температура антенны (ясное небо)" unit="К" hint="В дождь рассчитывается автоматически" {...bind(p, 'antenna_noise_temp_k')} />
      </fieldset>
    </div>
  )
}

/** Помехи: соседние спутники (по диаграмме антенны), кросс-поляризация, прочие с известным C/I. */
export function InterferenceEditor({ form, set }: InputProps) {
  const p = { form, set }
  const adjacent = form.adjacent_satellites
  const others = form.interference

  const updateAdjacent = (index: number, patch: Partial<AdjacentSatelliteRow>) =>
    set('adjacent_satellites', adjacent.map((row, i) => (i === index ? { ...row, ...patch } : row)))
  const updateOther = (index: number, patch: Partial<InterferenceRow>) =>
    set('interference', others.map((row, i) => (i === index ? { ...row, ...patch } : row)))

  return (
    <fieldset className="card">
      <legend>Помехи</legend>

      <h4>Соседние спутники (downlink)</h4>
      <p className="hint">
        C/I считается по углу между спутниками и диаграмме направленности антенны станции. Ширина и смещение несущей
        соседа определяют, какая часть её мощности попадает в вашу полосу.
      </p>
      <SelectField label="Диаграмма направленности" value={form.antenna_pattern} options={ANTENNA_PATTERNS} onChange={(v) => set('antenna_pattern', v)} />
      {adjacent.map((row, index) => (
        <div className="interference-card" key={index}>
          <div className="row-fields">
            <input type="text" placeholder="Название (необязательно)" aria-label="Название" value={row.name} onChange={(e) => updateAdjacent(index, { name: e.target.value })} />
            <input type="text" placeholder="Долгота, напр. 53.5E" aria-label="Долгота соседнего спутника" value={row.longitude} onChange={(e) => updateAdjacent(index, { longitude: e.target.value })} />
            <input type="text" inputMode="decimal" placeholder="EIRP, дБВт" aria-label="EIRP соседнего спутника, дБВт" value={row.eirp_dbw} onChange={(e) => updateAdjacent(index, { eirp_dbw: e.target.value })} />
          </div>
          <div className="row-fields">
            <input type="text" inputMode="decimal" placeholder="Ширина, МГц (пусто — как у несущей)" aria-label="Ширина несущей соседа, МГц" value={row.bandwidth_mhz} onChange={(e) => updateAdjacent(index, { bandwidth_mhz: e.target.value })} />
            <input type="text" inputMode="decimal" placeholder="Смещение центра, МГц" aria-label="Смещение центра, МГц" value={row.center_offset_mhz} onChange={(e) => updateAdjacent(index, { center_offset_mhz: e.target.value })} />
            <CheckboxField label="Ортогональная поляризация" checked={row.orthogonal_polarization} onChange={(v) => updateAdjacent(index, { orthogonal_polarization: v })} />
            <button type="button" className="secondary" onClick={() => set('adjacent_satellites', adjacent.filter((_, i) => i !== index))}>
              Удалить
            </button>
          </div>
        </div>
      ))}
      <button
        type="button"
        className="secondary"
        onClick={() =>
          set('adjacent_satellites', [
            ...adjacent,
            { name: '', longitude: '', eirp_dbw: '', bandwidth_mhz: '', center_offset_mhz: '', orthogonal_polarization: false },
          ])
        }
      >
        Добавить соседний спутник
      </button>

      <h4>Повторное использование частот (кросс-поляризация)</h4>
      <CheckboxField label="Обе поляризации спутника несут те же частоты" checked={form.reuse_enabled} onChange={(v) => set('reuse_enabled', v)} />
      {form.reuse_enabled && (
        <div className="row-fields">
          <NumberField label="XPD антенны станции" unit="дБ" hint="На оси, типично 30" {...bind(p, 'station_xpd_db')} />
          <NumberField label="XPD антенны спутника" unit="дБ" hint="Типично 30" {...bind(p, 'satellite_xpd_db')} />
        </div>
      )}
      {form.reuse_enabled && <p className="hint">Деполяризация в дожде добавляется автоматически (ITU-R P.618).</p>}

      <h4>Другие помехи с известным C/I</h4>
      <p className="hint">
        C/I — отношение полной мощности несущей к полной мощности помехи. Без ширины помеха считается занимающей
        ровно полосу вашей несущей.
      </p>
      {others.map((row, index) => (
        <div className="interference-card" key={index}>
          <div className="row-fields">
            <input type="text" placeholder="Название" aria-label="Название помехи" value={row.name} onChange={(e) => updateOther(index, { name: e.target.value })} />
            <input type="text" inputMode="decimal" placeholder="C/I, дБ" aria-label="C/I, дБ" value={row.c_over_i_db} onChange={(e) => updateOther(index, { c_over_i_db: e.target.value })} />
          </div>
          <div className="row-fields">
            <input type="text" inputMode="decimal" placeholder="Ширина помехи, МГц (пусто — как у несущей)" aria-label="Ширина помехи, МГц" value={row.bandwidth_mhz} onChange={(e) => updateOther(index, { bandwidth_mhz: e.target.value })} />
            <input type="text" inputMode="decimal" placeholder="Смещение центра, МГц" aria-label="Смещение центра помехи, МГц" value={row.center_offset_mhz} onChange={(e) => updateOther(index, { center_offset_mhz: e.target.value })} />
            <button type="button" className="secondary" onClick={() => set('interference', others.filter((_, i) => i !== index))}>
              Удалить
            </button>
          </div>
        </div>
      ))}
      <button
        type="button"
        className="secondary"
        onClick={() => set('interference', [...others, { name: '', c_over_i_db: '', bandwidth_mhz: '', center_offset_mhz: '' }])}
      >
        Добавить помеху
      </button>
    </fieldset>
  )
}
