import { CoordinateField, NumberField, SelectField } from './Field'
import {
  AMPLIFIER_TYPES,
  RAINFALL_MAPS,
  SOLVE_CHOICES,
  solveProblem,
  type BudgetForm,
  type DensityForm,
  type PowerMode,
  type RateKind,
  type SolveChoice,
  type SiteForm,
} from './budgetForm'
import type { ModCodInfo, ModemInfo } from './types'

type Update = (change: Partial<BudgetForm>) => void

interface BaseProps {
  form: BudgetForm
  update: Update
}

type FlatStringKey = {
  [K in keyof BudgetForm]: BudgetForm[K] extends string ? K : never
}[keyof BudgetForm]

function flat({ form, update }: BaseProps, key: FlatStringKey) {
  return { value: form[key], onChange: (value: string) => update({ [key]: value } as Partial<BudgetForm>) }
}

const RATE_LABELS: Record<RateKind, string> = {
  information_rate: 'Информационная скорость',
  symbol_rate: 'Символьная скорость',
  occupied_bandwidth: 'Занимаемая полоса',
}

const RATE_UNITS: Record<RateKind, string> = {
  information_rate: 'Мбит/с',
  symbol_rate: 'Мбод',
  occupied_bandwidth: 'МГц',
}

const POLARIZATIONS: [string, string][] = [
  ['45', 'Круговая'],
  ['0', 'Линейная горизонтальная (наклон 0° по ITU-R)'],
  ['90', 'Линейная вертикальная (наклон 90° по ITU-R)'],
]

function SiteFields({ site, onChange }: { site: SiteForm; onChange: (site: SiteForm) => void }) {
  const text = (key: keyof SiteForm) => ({ value: site[key], onChange: (value: string) => onChange({ ...site, [key]: value }) })
  return (
    <>
      <CoordinateField label="Широта" axis="lat" {...text('latitude')} />
      <CoordinateField label="Долгота" axis="lon" {...text('longitude')} />
      <NumberField label="Высота над уровнем моря" unit="м" {...text('altitude_m')} />
      <NumberField label="Частота" unit="ГГц" {...text('frequency_ghz')} />
      <label className="field">
        <span className="field-label">Поляризация</span>
        <select value={site.polarization_tilt_deg} onChange={(e) => onChange({ ...site, polarization_tilt_deg: e.target.value })}>
          {POLARIZATIONS.map(([value, label]) => (
            <option key={value} value={value}>{label}</option>
          ))}
        </select>
        <span className="hint">Для расчёта дождя. У SatMaster подписи H/V для дождя обратные — сверяйте по наклону.</span>
      </label>
      <NumberField label="Диаметр антенны" unit="м" {...text('antenna_diameter_m')} />
      <NumberField label="КПД антенны" unit="0–1" {...text('antenna_efficiency')} />
      <NumberField label="Усиление антенны (вместо КПД)" unit="дБи" hint="Пусто — считается по диаметру и КПД" {...text('antenna_gain_dbi')} />
      <NumberField label="Coupling loss (волновод)" unit="дБ" {...text('coupling_loss_db')} />
      <NumberField label="Antenna mispoint loss" unit="дБ" {...text('mispoint_loss_db')} />
      <NumberField label="Прочие потери" unit="дБ" hint="Выигрыш от разнесения — отрицательный" {...text('other_losses_db')} />
    </>
  )
}

function DensityFields({ title, value, onChange }: { title: string; value: DensityForm; onChange: (value: DensityForm) => void }) {
  const text = (key: keyof DensityForm) => ({ value: value[key], onChange: (v: string) => onChange({ ...value, [key]: v }) })
  return (
    <fieldset className="card">
      <legend>{title}</legend>
      <NumberField label="Csat/ACIo (соседний канал)" unit="дБ·Гц" {...text('adjacent_channel_dbhz')} />
      <NumberField label="Csat/ASIo (соседний спутник)" unit="дБ·Гц" {...text('adjacent_satellite_dbhz')} />
      <NumberField label="Csat/CCIo (совмещённый канал)" unit="дБ·Гц" {...text('co_channel_dbhz')} />
    </fieldset>
  )
}

const POWER_MODES: [PowerMode, string][] = [
  ['sized', 'Подобрать минимальную мощность (MIN)'],
  ['eirp', 'Задать EIRP несущей'],
  ['hpa_power', 'Задать мощность HPA'],
]

export function BudgetUplinkInputs(props: BaseProps) {
  const { form, update } = props
  return (
    <div className="grid">
      <fieldset className="card">
        <legend>Станция uplink</legend>
        <SiteFields site={form.uplink} onChange={(uplink) => update({ uplink })} />
      </fieldset>
      <fieldset className="card">
        <legend>Усилитель и мощность</legend>
        {form.solve_for === 'uplink_power' && <p className="hint">Мощность будет подобрана (минимальная).</p>}
        <label className="field">
          <span className="field-label">Мощность передатчика</span>
          <select value={form.power_mode} onChange={(e) => update({ power_mode: e.target.value as PowerMode })}>
            {POWER_MODES.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        {form.power_mode !== 'sized' && (
          <NumberField
            label={form.power_mode === 'eirp' ? 'EIRP несущей в ясную погоду' : 'Мощность HPA'}
            unit={form.power_mode === 'eirp' ? 'дБВт' : 'Вт'}
            {...flat(props, 'power_value')}
          />
        )}
        <SelectField label="Тип усилителя HPA" value={form.hpa_type} options={AMPLIFIER_TYPES} onChange={(hpa_type) => update({ hpa_type })} />
        <NumberField
          label="HPA output back-off"
          unit="дБ"
          hint="Пусто — автоматически по ModCod и типу усилителя (APSK требует большего отступа, чем QPSK)"
          {...flat(props, 'hpa_output_backoff_db')}
        />
        <NumberField label="Доступная регулировка мощности (power control)" unit="дБ" {...flat(props, 'power_control_db')} />
        <NumberField label="Несущих на HPA" {...flat(props, 'carriers_per_hpa')} />
        <NumberField label="HPA C/IMo" unit="дБ·Гц" {...flat(props, 'hpa_c_over_imo_dbhz')} />
      </fieldset>
      <DensityFields title="Помехи (uplink)" value={form.uplink_density} onChange={(uplink_density) => update({ uplink_density })} />
    </div>
  )
}

export function BudgetDownlinkInputs(props: BaseProps) {
  const { form, update } = props
  return (
    <div className="grid">
      <fieldset className="card">
        <legend>Станция downlink</legend>
        <SiteFields site={form.downlink} onChange={(downlink) => update({ downlink })} />
      </fieldset>
      <fieldset className="card">
        <legend>Шум приёмника</legend>
        <NumberField label="Шум антенны (ясное небо)" unit="К" {...flat(props, 'antenna_noise_temperature_k')} />
        <label className="field">
          <span className="field-label">LNB задан как</span>
          <select value={form.lnb_kind} onChange={(e) => update({ lnb_kind: e.target.value as BudgetForm['lnb_kind'] })}>
            <option value="noise_figure">шум-фактор, дБ</option>
            <option value="temperature">шумовая температура, К</option>
          </select>
        </label>
        <NumberField label={form.lnb_kind === 'noise_figure' ? 'Шум-фактор LNB' : 'Температура LNB'} unit={form.lnb_kind === 'noise_figure' ? 'дБ' : 'К'} {...flat(props, 'lnb_value')} />
        <NumberField label="Опорная температура T0" unit="К" hint="Стандартно 290" {...flat(props, 'reference_temperature_k')} />
        <NumberField label="Средняя радиационная температура дождя" unit="К" hint="Пусто — приземная температура по ITU-R P.1510" {...flat(props, 'mean_radiating_temperature_k')} />
      </fieldset>
      <DensityFields title="Помехи (downlink)" value={form.downlink_density} onChange={(downlink_density) => update({ downlink_density })} />
    </div>
  )
}

interface GeneralProps extends BaseProps {
  modems: ModemInfo[]
  modcods: ModCodInfo[]
}

/** Спутник и транспондер, несущая, доступность и погода. */
export function BudgetGeneralInputs(props: GeneralProps) {
  const { form, update, modems, modcods } = props
  const modulations = [...new Set(modcods.map((m) => m.modulation))]
  const fecRates = modcods.filter((m) => m.modulation === form.modulation).map((m) => m.fec_rate)
  const setModulation = (modulation: string) => {
    const available = modcods.filter((m) => m.modulation === modulation).map((m) => m.fec_rate)
    update({ modulation, fec_rate: available.includes(form.fec_rate) ? form.fec_rate : (available[0] ?? form.fec_rate) })
  }
  const problem = solveProblem(form)
  return (
    <div className="grid">
      <fieldset className="card">
        <legend>Задача</legend>
        <label className="field">
          <span className="field-label">Что подобрать</span>
          <select value={form.solve_for} onChange={(e) => update({ solve_for: e.target.value as SolveChoice })}>
            {SOLVE_CHOICES.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
          <span className="hint">
            Остальные данные считаются заданными. Подбор находит предельное значение, при котором запас в обоих дождевых
            случаях равен нулю на выбранной доступности.
          </span>
        </label>
        {problem && <p className="hint hint-error">{problem}</p>}
      </fieldset>

      <fieldset className="card">
        <legend>Спутник и транспондер</legend>
        <CoordinateField label="Долгота спутника" axis="lon" {...flat(props, 'satellite_longitude')} />
        <SelectField label="Усилитель транспондера" value={form.transponder_type} options={AMPLIFIER_TYPES} onChange={(transponder_type) => update({ transponder_type })} />
        <NumberField label="SFD reference" unit="дБВт/м²" {...flat(props, 'sfd_reference_dbw_m2')} />
        <NumberField label="G/T reference" unit="дБ/К" {...flat(props, 'g_over_t_reference_db_k')} />
        <NumberField label="G/T спутника в точке uplink (Receive G/T)" unit="дБ/К" hint="Из карты покрытия или вручную" {...flat(props, 'g_over_t_uplink_db_k')} />
        <NumberField label="Attenuator pad (gain step)" unit="дБ" {...flat(props, 'attenuator_pad_db')} />
        <NumberField label="EIRP насыщения в точке downlink" unit="дБВт" hint="Из карты покрытия или вручную" {...flat(props, 'eirp_saturation_dbw')} />
        <NumberField label="Полоса транспондера" unit="МГц" {...flat(props, 'bandwidth_mhz')} />
        <NumberField
          label="Input back-off total"
          unit="дБ"
          hint="Пусто — автоматически: из OBO по характеристике усилителя, а если и OBO пусто — по ModCod"
          {...flat(props, 'ibo_total_db')}
        />
        <NumberField label="Output back-off total" unit="дБ" hint="Пусто — автоматически (по IBO или по ModCod)" {...flat(props, 'obo_total_db')} />
        <NumberField
          label="C/IM транспондера"
          unit="дБ"
          hint="Пусто — интермодуляции нет (одна несущая). Для многонесущего режима задайте по данным спутника"
          {...flat(props, 'c_over_im_db')}
        />
      </fieldset>

      <fieldset className="card">
        <legend>Несущая</legend>
        <label className="field">
          <span className="field-label">Модем</span>
          <select value={form.modem_id} onChange={(e) => update({ modem_id: e.target.value })}>
            <option value="">Стандарт DVB-S2 (идеальные пороги)</option>
            {modems.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
        </label>
        <SelectField label="Модуляция" value={form.modulation} options={modulations.length ? modulations : [form.modulation]} onChange={setModulation} />
        <SelectField label="Код FEC" value={form.fec_rate} options={fecRates.length ? fecRates : [form.fec_rate]} onChange={(fec_rate) => update({ fec_rate })} />
        <label className="field">
          <span className="field-label">Скорость задана как</span>
          <select value={form.rate_kind} onChange={(e) => update({ rate_kind: e.target.value as RateKind })}>
            <option value="information_rate">информационная скорость, Мбит/с</option>
            <option value="symbol_rate">символьная скорость, Мбод</option>
            <option value="occupied_bandwidth">занимаемая полоса, МГц</option>
          </select>
        </label>
        <NumberField
          label={RATE_LABELS[form.rate_kind]}
          unit={RATE_UNITS[form.rate_kind]}
          hint={form.solve_for === 'information_rate' ? 'Можно оставить пустым: скорость будет найдена' : 'Остальные скорости и полосы показаны в отчёте'}
          {...flat(props, 'rate_value')}
        />
        <NumberField label="Overhead" unit="%" {...flat(props, 'overhead_pct')} />
        <NumberField label="Spreading gain" unit="дБ" {...flat(props, 'spreading_gain_db')} />
        <NumberField label="Roll-off" unit="0–1" {...flat(props, 'roll_off')} />
        <NumberField label="Carrier spacing factor" {...flat(props, 'spacing_factor')} />
        <NumberField label="Шаг выделения полосы" unit="МГц" {...flat(props, 'allocation_step_mhz')} />
        <NumberField label="Implementation loss" unit="дБ" {...flat(props, 'implementation_loss_db')} />
        <NumberField label="System margin" unit="дБ" {...flat(props, 'system_margin_db')} />
      </fieldset>

      <fieldset className="card">
        <legend>Доступность и погода</legend>
        <NumberField label="Общая доступность (средний год)" unit="%" hint="95 – 99.99" {...flat(props, 'overall_availability_pct')} />
        <NumberField label="Доступность uplink" unit="%" hint="Пусто — делится автоматически (AUTO)" {...flat(props, 'uplink_availability_pct')} />
        <SelectField label="Карта интенсивности дождя" value={form.rainfall_map} options={RAINFALL_MAPS} onChange={(rainfall_map) => update({ rainfall_map })} />
        <p className="hint">Остальная погода (газы, облака, сцинтилляции) берётся из карт ITU-R по координатам станций.</p>
      </fieldset>
    </div>
  )
}
