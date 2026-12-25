import { deleteSatelliteProfile, fetchNeighbourCandidates, saveSatelliteProfile } from './api'
import { CitySearch, SatellitePicker } from './CatalogPickers'
import { useState } from 'react'
import { CheckboxField, ChoiceField, CoordinateField, Info, NumberField, RadioField, SelectField } from './Field'
import {
  AMPLIFIER_TYPES,
  TRANSPONDER_TYPES,
  bandHint,
  applySatelliteProfile,
  profileFromForm,
  ANTENNA_PATTERNS,
  availabilityFromLegs,
  emptyNeighbour,
  neighbourFromCandidate,
  RAINFALL_CHOICES,
  ROLL_OFFS,
  SOLVE_CHOICES,
  STANDARDS,
  STATION_TYPE_CHOICES,
  THRESHOLD_CHOICES,
  ebToEs,
  esToEb,
  withThresholdMode,
  solveProblem,
  type BudgetForm,
  type DensityForm,
  type NeighbourForm,
  type PowerMode,
  type RateKind,
  type SiteForm,
  type SolveChoice,
  type ThresholdMode,
} from './budgetForm'
import type { NeighbourCandidate } from './budgetTypes'
import { parseCoordinate } from './coordinates'
import type { ModCodInfo, ModemInfo } from './types'

type Update = (change: Partial<BudgetForm>) => void

export interface BaseProps {
  form: BudgetForm
  update: Update
}

type FlatStringKey = {
  [K in keyof BudgetForm]: BudgetForm[K] extends string ? K : never
}[keyof BudgetForm]

function flat({ form, update }: BaseProps, key: FlatStringKey) {
  return { value: form[key], onChange: (value: string) => update({ [key]: value } as Partial<BudgetForm>) }
}

export const POLARIZATIONS: [string, string][] = [
  ['circular', 'Круговая'],
  ['horizontal', 'Линейная горизонтальная (Horizontal)'],
  ['vertical', 'Линейная вертикальная (Vertical)'],
]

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

const POWER_MODES: [PowerMode, string][] = [
  ['sized', 'AUTO: подобрать минимальную мощность'],
  ['eirp', 'Задать EIRP несущей'],
  ['hpa_power', 'Задать мощность HPA (BUC)'],
]

/** Рабочая точка транспондера по умолчанию: пояснение к полям IBO и OBO. */
const OPERATING_POINT_INFO = "Без IBO и OBO рабочая точка — как у SatMaster: при нескольких несущих OBO 3 дБ и IBO по характеристике усилителя (TWTA 6.29, LTWTA 4.48, SSPA 3.32 дБ), у одной несущей — точка её ModCod. Заданное одно значение даёт второе по характеристике (она зависит от типа усилителя и числа несущих)."

/** Roll-off для списка: из стандарта; введённое в полном виде нестандартное значение остаётся в списке. */
function rollOffChoices(form: BudgetForm): [string, string][] {
  const values = ROLL_OFFS[form.standard] ?? ROLL_OFFS['DVB-S2']
  const all = form.roll_off !== '' && !values.includes(form.roll_off) ? [...values, form.roll_off] : values
  return all.map((v): [string, string] => [v, v])
}

/** Данные выбранного ModCod из стандарта (ETSI EN 302 307-1/-2); с пилотами η меньше на долю пилотных символов кадра. */
function ModCodDetails({ modcod, pilots }: { modcod: ModCodInfo | undefined; pilots: boolean }) {
  if (!modcod) return null
  const num = (v: number, d = 2) => v.toLocaleString('ru-RU', { maximumFractionDigits: d })
  const withPilots =
    pilots && modcod.plframe_efficiency != null && modcod.plframe_efficiency_pilots != null
      ? (modcod.spectral_efficiency * modcod.plframe_efficiency_pilots) / modcod.plframe_efficiency
      : null
  const parts = [
    withPilots === null ? `η = ${num(modcod.spectral_efficiency, 6)} бит/симв` : `η = ${num(withPilots, 6)} бит/симв (с пилотами)`,
    `требуемый Es/No ${num(modcod.ideal_es_n0_db)} дБ`,
  ]
  if (modcod.csat_hard_limiter_db != null) parts.push(`Csat/(N0·Rs) через жёсткий ограничитель ${num(modcod.csat_hard_limiter_db)} дБ`)
  if (modcod.plframe_efficiency != null && modcod.plframe_efficiency_pilots != null) {
    parts.push(`доля информационных символов в кадре ${num(modcod.plframe_efficiency * 100, 2)} % (с пилотами ${num(modcod.plframe_efficiency_pilots * 100, 2)} %)`)
  }
  return <p className="hint">{parts.join(' · ')}</p>
}

/**
 * Требуемый порог демодулятора: берётся из выбранного ModCod (стандарт ETSI или модем) либо вводится вручную —
 * как Es/N0 или как Eb/N0 (у оборудования свои значения, они включают потери демодулятора).
 */
function ThresholdFields({ form, update, modcod }: BaseProps & { modcod: ModCodInfo | undefined }) {
  const num = (v: number) => v.toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  const typed = Number(form.threshold_value.replace(',', '.'))
  const hasTyped = form.threshold_value.trim() !== '' && Number.isFinite(typed)
  const eta = modcod?.spectral_efficiency
  // что выводится рядом: для ModCod — оба значения, для ручного ввода — пересчёт во вторую величину
  let converted = ''
  if (form.threshold_mode === 'modcod' && modcod) {
    converted = `Из ModCod: Es/N0 ${num(modcod.ideal_es_n0_db)} дБ · Eb/N0 ${num(esToEb(modcod.ideal_es_n0_db, modcod.spectral_efficiency))} дБ`
  } else if (hasTyped && eta !== undefined) {
    converted =
      form.threshold_mode === 'es_n0'
        ? `Eb/N0 = ${num(esToEb(typed, eta))} дБ (Es/N0 − 10·lg η, η = ${eta.toLocaleString('ru-RU', { maximumFractionDigits: 6 })})`
        : `Es/N0 = ${num(ebToEs(typed, eta))} дБ (Eb/N0 + 10·lg η, η = ${eta.toLocaleString('ru-RU', { maximumFractionDigits: 6 })})`
  }
  return (
    <>
      <RadioField
        label="Требуемый порог демодулятора"
        value={form.threshold_mode}
        choices={THRESHOLD_CHOICES}
        onChange={(mode) => update(withThresholdMode(form, mode as ThresholdMode, modcod))}
        info="Скорость и полоса всегда следуют из выбранного ModCod; порог можно взять у него или ввести значение своего оборудования (Es/N0 или Eb/N0 на информационный бит). Введённый порог не меняется при выборе другого ModCod. Потери демодулятора добавляет поле Implementation loss: если введённый порог их уже содержит, оставьте его пустым."
      />
      {form.threshold_mode !== 'modcod' && (
        <NumberField
          label={form.threshold_mode === 'es_n0' ? 'Требуемый Es/N0' : 'Требуемый Eb/N0'}
          unit="дБ"
          required
          {...flat({ form, update }, 'threshold_value')}
        />
      )}
      {converted && <p className="hint">{converted}</p>}
    </>
  )
}

/** Пояснение: что значат «*» и «AUTO». */
export function RequiredLegend() {
  return (
    <p className="legend-note">
      <span className="required">*</span> — обязательное поле. Пустые поля (<strong>AUTO</strong>) программа заполнит сама — как SatMaster или по картам ITU-R — и
      покажет выбор в отчёте.
    </p>
  )
}

/** Станция: обязательные поля всегда, необязательные — только в полном виде. */
function SiteFields({ site, onChange, full }: { site: SiteForm; onChange: (site: SiteForm) => void; full: boolean }) {
  const text = (key: keyof SiteForm) => ({ value: site[key], onChange: (value: string) => onChange({ ...site, [key]: value }) })
  return (
    <>
      <CitySearch onPick={(latitude, longitude) => onChange({ ...site, latitude, longitude })} />
      <CoordinateField label="Широта" axis="lat" required {...text('latitude')} />
      <CoordinateField label="Долгота" axis="lon" required {...text('longitude')} />
      <NumberField label="Частота" unit="ГГц" required hint={bandHint(site.frequency_ghz)} {...text('frequency_ghz')} />
      <NumberField label="Диаметр антенны" unit="м" required {...text('antenna_diameter_m')} />
      <ChoiceField
        label="Тип станции"
        value={site.station_type}
        choices={STATION_TYPE_CHOICES}
        onChange={(station_type) => onChange({ ...site, station_type })}
        info="Потери в облучателе, ошибка наведения и эффективность антенны подбираются по типу станции, диаметру антенны и диапазону."
      />
      <ChoiceField
        label="Поляризация"
        value={site.polarization}
        choices={POLARIZATIONS}
        autoLabel="AUTO (круговая)"
        info="Влияет только на дождь (ITU-R P.838). По диапазону не выбирается. Названия как у SatMaster; у линейной поляризации учитывается скос плоскости на станции (зависит от места станции и долготы спутника)."
        onChange={(polarization) => onChange({ ...site, polarization, polarization_tilt_deg: '' })}
      />
      {full && (
        <>
          <NumberField label="Высота над уровнем моря" unit="м" hint="AUTO: карта ITU-R P.1511" {...text('altitude_m')} />
          <NumberField
            label="КПД антенны"
            unit="0–1"
            hint="AUTO: C 0.65 / 0.70, Ku 0.60 / 0.65 (передача / приём)"
            info="По таблице усиления методики; паспорта антенн дают 0.63–0.69."
            {...text('antenna_efficiency')}
          />
          <NumberField label="Усиление антенны (вместо КПД)" unit="дБи" hint="AUTO: по диаметру и КПД" {...text('antenna_gain_dbi')} />
          <NumberField label="Coupling loss" unit="дБ" hint="AUTO: по типу станции" info="Потери между фланцем антенны и HPA / LNB (в SatMaster — Coupling loss, в отчёте — Waveguide loss). AUTO: VSAT 0.3, HUB 1.0, стандартная 0.5 дБ." {...text('coupling_loss_db')} />
          <NumberField label="Antenna mispoint loss" unit="дБ" hint="AUTO: по диаметру и диапазону" {...text('mispoint_loss_db')} />
          <NumberField label="Прочие потери" unit="дБ" hint="AUTO: 0" info="Выигрыш от разнесения — отрицательное значение." {...text('other_losses_db')} />
        </>
      )}
    </>
  )
}

function DensityFields({ title, value, onChange }: { title: string; value: DensityForm; onChange: (value: DensityForm) => void }) {
  const text = (key: Exclude<keyof DensityForm, 'none'>) => ({ value: value[key], onChange: (v: string) => onChange({ ...value, [key]: v }) })
  return (
    <fieldset className="card">
      <legend>
        {title}
        <Info text="Пусто — типовые значения методики: соседний канал 142, кросс-поляризация / совмещённый канал 106 в Ku и 96 в C (одни и те же для линий вверх и вниз); соседний спутник — 100 дБ·Гц, как у SatMaster, либо по списку соседей." />
      </legend>
      <CheckboxField label="Без помех соседнего и совмещённого канала" checked={value.none} onChange={(none) => onChange({ ...value, none })} />
      <NumberField label="Csat/ACIo (соседний канал)" unit="дБ·Гц" hint="AUTO: 142" {...text('adjacent_channel_dbhz')} />
      <NumberField label="Csat/ASIo (соседний спутник)" unit="дБ·Гц" hint="AUTO: 100 (как SatMaster) или по списку соседей" {...text('adjacent_satellite_dbhz')} />
      <NumberField label="Csat/CCIo (кросс-поляризация / совмещённый канал, XPIo)" unit="дБ·Гц" hint="AUTO: 106 в Ku, 96 в C" {...text('co_channel_dbhz')} />
    </fieldset>
  )
}


/** Соседние спутники: помеха считается по диаграммам направленности антенн станций (ITU-R S.580 / S.465 / S.731). */
/** Спутники каталога рядом с нашим слотом: кнопка «Подобрать по каталогу» и «Добавить» у каждого. */
function NeighbourCandidates({ form, onAdd }: { form: BudgetForm; onAdd: (candidate: NeighbourCandidate) => void }) {
  const [found, setFound] = useState<NeighbourCandidate[] | null>(null)
  const [error, setError] = useState('')
  const parsed = parseCoordinate(form.satellite_longitude, 'lon')
  const load = async () => {
    if (!parsed.ok) return
    setError('')
    try {
      setFound(await fetchNeighbourCandidates(parsed.value))
    } catch (e) {
      setFound(null)
      setError(e instanceof Error ? e.message : 'Не удалось получить каталог')
    }
  }
  return (
    <div className="picker">
      <div className="actions">
        <button type="button" className="secondary" disabled={!parsed.ok} onClick={load}>
          Подобрать соседей по каталогу
        </button>
      </div>
      {!parsed.ok && <p className="hint">Сначала задайте долготу спутника.</p>}
      {error && <p className="hint-error">{error}</p>}
      {found && (
        <>
          <p className="hint">
            Спутники, удерживающие слот в пределах 6° от нашего. В каталоге только положения: какие из них работают в вашей полосе и
            покрывают ту же зону, неизвестно — добавьте те, что действительно мешают (с их мощностью и полосой, если знаете).
          </p>
          {found.length === 0 && <p className="hint">Рядом никого нет (или каталог пуст).</p>}
          <ul className="candidates">
            {found.map((c) => (
              <li key={c.id}>
                {c.name} — {c.east ? '+' : '−'}
                {c.separation_deg.toLocaleString('ru-RU', { maximumFractionDigits: 2 })}° ({c.longitude_deg.toLocaleString('ru-RU', { maximumFractionDigits: 2 })}°)
                <button type="button" className="secondary" onClick={() => onAdd(c)}>
                  Добавить
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}

function NeighbourFields(props: BaseProps) {
  const { form, update } = props
  const change = (index: number, patch: Partial<NeighbourForm>) =>
    update({ neighbours: form.neighbours.map((n, i) => (i === index ? { ...n, ...patch } : n)) })
  return (
    <fieldset className="card">
      <legend>
        Соседние спутники
        <Info text="Без соседей Csat/ASIo = 100 дБ·Гц, как у SatMaster (поле Csat/ASIo во вкладке станции задаёт своё). Для каждого перечисленного соседа программа находит угол между спутниками со станции и подавление её антенны (Uplink и Downlink отдельно) и подставляет полученное Csat/ASIo вместо 100." />
      </legend>
      <CheckboxField
        label="Два типовых соседа на ±2° вместо 100 дБ·Гц"
        info="Сеть того же класса, что наша: Csat/ASIo по диаграмме каждой антенны (чем меньше антенна, тем хуже подавление) и по полосе транспондера. Антенны крупнее 2.4 м получают меньше помех, чем у SatMaster, мелкие — больше. Снято (по умолчанию) — 100 дБ·Гц, как у SatMaster."
        checked={form.typical_neighbours}
        onChange={(typical_neighbours) => update({ typical_neighbours })}
      />
      <NeighbourCandidates form={form} onAdd={(candidate) => update({ neighbours: [...form.neighbours, neighbourFromCandidate(candidate)] })} />
      {form.neighbours.map((n, index) => (
        <div key={index} className="neighbour">
          <h4>Сосед {index + 1}</h4>
          <SatellitePicker
            label="Спутник (из каталога)"
            onPick={(longitude, satellite) => {
              const own = Number(form.eirp_saturation_dbw.replace(',', '.'))
              const theirs = satellite.profile?.eirp_saturation_dbw
              change(index, {
                longitude,
                name: satellite.name,
                ...(satellite.profile?.bandwidth_mhz != null ? { bandwidth_mhz: String(satellite.profile.bandwidth_mhz) } : {}),
                ...(theirs != null && Number.isFinite(own) && form.eirp_saturation_dbw.trim() !== ''
                  ? { power_offset_db: String(Number((theirs - own).toFixed(2))) }
                  : {}),
              })
            }}
          />
          <CoordinateField label="Долгота соседнего спутника" axis="lon" required value={n.longitude} onChange={(longitude) => change(index, { longitude })} />
          <label className="field">
            <span className="field-label">Название</span>
            <input type="text" value={n.name} placeholder="AUTO: позиция" onChange={(e) => change(index, { name: e.target.value })} />
          </label>
          <NumberField label="Мощность соседа выше нашей" unit="дБ" hint="AUTO: 0 (сеть того же класса). Отрицательное — слабее" value={n.power_offset_db} onChange={(power_offset_db) => change(index, { power_offset_db })} />
          <NumberField label="Полоса соседа" unit="МГц" hint="AUTO: как у нашего транспондера" value={n.bandwidth_mhz} onChange={(bandwidth_mhz) => change(index, { bandwidth_mhz })} />
          <NumberField label="Смещение центра частоты соседа" unit="МГц" hint="AUTO: 0 (полосы совпадают)" value={n.center_offset_mhz} onChange={(center_offset_mhz) => change(index, { center_offset_mhz })} />
          <CheckboxField label="Сосед работает на противоположной поляризации (диаграмма S.731-1)" checked={n.orthogonal} onChange={(orthogonal) => change(index, { orthogonal })} />
          <button type="button" className="secondary" onClick={() => update({ neighbours: form.neighbours.filter((_, i) => i !== index) })}>
            Убрать соседа {index + 1}
          </button>
        </div>
      ))}
      <div className="actions">
        <button type="button" className="secondary" onClick={() => update({ neighbours: [...form.neighbours, emptyNeighbour()] })}>
          Добавить соседний спутник
        </button>
      </div>
      {form.neighbours.length > 0 && (
        <SelectField label="Огибающая боковых лепестков антенн" value={form.antenna_pattern} options={ANTENNA_PATTERNS} autoLabel="AUTO (ITU-R S.580-6)" onChange={(antenna_pattern) => update({ antenna_pattern })} />
      )}
      <CheckboxField label="Повторное использование частот на другой поляризации" info="Добавляет кросс-поляризационную помеху C/XPI на каждой линии: XPD антенн станции и спутника плюс деполяризация в дожде (ITU-R P.618)." checked={form.reuse} onChange={(reuse) => update({ reuse })} />
      {form.reuse && (
        <>
          <NumberField label="Изоляция по кросс-поляризации антенны станции (XPD)" unit="дБ" hint="AUTO: 30" {...flat(props, 'station_xpd_db')} />
          <NumberField label="Изоляция по кросс-поляризации антенны спутника (XPD)" unit="дБ" hint="AUTO: 30 (дождь добавляется по ITU-R P.618)" {...flat(props, 'satellite_xpd_db')} />
        </>
      )}
    </fieldset>
  )
}

/** Задача и мощность: общий блок быстрого и полного вида. */
function TaskFields(props: BaseProps) {
  const { form, update } = props
  const problem = solveProblem(form)
  return (
    <fieldset className="card">
      <legend>Задача и мощность</legend>
      <ChoiceField
        label="Что подобрать"
        value={form.solve_for}
        choices={SOLVE_CHOICES}
        onChange={(solve_for) => update({ solve_for: solve_for as SolveChoice })}
        info="Остальные данные считаются заданными. Подбор находит предельное значение, при котором запас в обоих дождевых случаях равен нулю на выбранной доступности."
      />
      {problem && <p className="hint hint-error">{problem}</p>}
      {form.solve_for === 'uplink_power' ? (
        <p className="hint">Мощность будет подобрана (минимальная).</p>
      ) : (
        <ChoiceField
          label="Мощность передатчика"
          value={form.power_mode}
          choices={POWER_MODES}
          onChange={(power_mode) => update({ power_mode: power_mode as PowerMode })}
        />
      )}
      {form.solve_for !== 'uplink_power' && form.power_mode !== 'sized' && (
        <NumberField
          label={form.power_mode === 'eirp' ? 'EIRP несущей в ясную погоду' : 'Мощность HPA'}
          unit={form.power_mode === 'eirp' ? 'дБВт' : 'Вт'}
          required
          {...flat(props, 'power_value')}
        />
      )}
    </fieldset>
  )
}

function CarrierFields(props: BaseProps & { modems: ModemInfo[]; modcods: ModCodInfo[]; full: boolean }) {
  const { form, update, modems, modcods, full } = props
  const modulations = [...new Set(modcods.map((m) => m.modulation))]
  const fecRates = modcods.filter((m) => m.modulation === form.modulation).map((m) => m.fec_rate)
  const setModulation = (modulation: string) => {
    const available = modcods.filter((m) => m.modulation === modulation).map((m) => m.fec_rate)
    update({ modulation, fec_rate: available.includes(form.fec_rate) ? form.fec_rate : (available[0] ?? form.fec_rate) })
  }
  return (
    <fieldset className="card">
      <legend>Несущая</legend>
      <label className="field">
        <span className="field-label">Модем</span>
        <select value={form.modem_id} onChange={(e) => update({ modem_id: e.target.value })}>
          <option value="">По умолчанию: стандарт ниже (идеальные пороги ETSI)</option>
          {modems.map((m) => (
            <option key={m.id} value={m.id}>{m.name}</option>
          ))}
        </select>
      </label>
      <SelectField
        label="Стандарт ModCod"
        required
        value={form.standard}
        options={STANDARDS}
        onChange={(standard) => update({ standard })}
      />
      {form.modem_id !== '' && (
        <p className="hint">
          Выбран модем: берутся его ModCod и пределы символьной скорости, стандарт не используется.
          {modems.find((m) => String(m.id) === form.modem_id)?.source ? ` Источник: ${modems.find((m) => String(m.id) === form.modem_id)?.source}` : ''}
        </p>
      )}
      <SelectField label="Модуляция" required value={form.modulation} options={modulations.length ? modulations : [form.modulation]} onChange={setModulation} />
      <SelectField label="Код FEC" required value={form.fec_rate} options={fecRates.length ? fecRates : [form.fec_rate]} onChange={(fec_rate) => update({ fec_rate })} />
      {form.modem_id === '' && (
        <CheckboxField
          label="Пилоты (pilots)"
          info="Пилотные символы DVB-S2 (36 после каждых 16 слотов кадра) уменьшают спектральную эффективность: у 8PSK 3/4 η 2.2281 → 2.1775 бит/симв (FEC code rate 0.7258, как печатает SatMaster). Порог Es/No не меняется. Отметьте, если в SatMaster выбран ModCod «…, pilots»."
          checked={form.pilots}
          onChange={(pilots) => update({ pilots })}
        />
      )}
      <ModCodDetails modcod={modcods.find((m) => m.modulation === form.modulation && m.fec_rate === form.fec_rate)} pilots={form.pilots && form.modem_id === ''} />
      <ThresholdFields form={form} update={update} modcod={modcods.find((m) => m.modulation === form.modulation && m.fec_rate === form.fec_rate)} />
      <ChoiceField
        label="Скорость задана как"
        value={form.rate_kind}
        choices={[
          ['information_rate', 'информационная скорость, Мбит/с'],
          ['symbol_rate', 'символьная скорость, Мбод'],
          ['occupied_bandwidth', 'занимаемая полоса, МГц'],
        ]}
        onChange={(rate_kind) => update({ rate_kind: rate_kind as RateKind })}
      />
      <NumberField
        label={RATE_LABELS[form.rate_kind]}
        unit={RATE_UNITS[form.rate_kind]}
        required={form.solve_for !== 'information_rate'}
        hint={form.solve_for === 'information_rate' ? 'Можно оставить пустым: скорость будет найдена' : undefined}
        {...flat(props, 'rate_value')}
      />
      {!full && (
        <ChoiceField
          label="Roll-off"
          value={form.roll_off}
          choices={rollOffChoices(form)}
          autoLabel="AUTO (0.20)"
          onChange={(roll_off) => update({ roll_off })}
          info="Занимаемая полоса = символьная скорость × (1 + roll-off); расстояние между несущими AUTO = 1 + roll-off."
        />
      )}
      {full && (
        <>
          <NumberField label="Overhead" unit="%" hint="AUTO: 0" {...flat(props, 'overhead_pct')} />
          <NumberField label="Spreading gain" unit="дБ" hint="AUTO: 0" {...flat(props, 'spreading_gain_db')} />
          <NumberField label="Roll-off" unit="0–1" hint="AUTO: 0.20" info="DVB-S2: 0.35 / 0.25 / 0.20; DVB-S2X ещё 0.15 / 0.10 / 0.05." {...flat(props, 'roll_off')} />
          <NumberField label="Carrier spacing factor" hint="AUTO: 1 + roll-off" info="Полоса, выделяемая на несущую, = символьная скорость × это число." {...flat(props, 'spacing_factor')} />
          <NumberField label="Шаг выделения полосы" unit="МГц" hint="AUTO: 0.01" {...flat(props, 'allocation_step_mhz')} />
          <NumberField label="Implementation loss" unit="дБ" hint="AUTO: 0 (идеальный демодулятор)" {...flat(props, 'implementation_loss_db')} />
          <NumberField label="System margin" unit="дБ" hint="AUTO: 1.0" info="Типично 0.5–1.5 дБ: запас на старение, температуру и неучтённое." {...flat(props, 'system_margin_db')} />
        </>
      )}
    </fieldset>
  )
}

function AvailabilityFields(props: BaseProps & { full: boolean }) {
  const { form, update, full } = props
  const byLegs = full ? availabilityFromLegs(form) : null
  return (
    <fieldset className="card">
      <legend>Доступность</legend>
      <NumberField
        label="Общая доступность (средний год)"
        unit="%"
        hint={
          byLegs === null
            ? '95 – 99.99; пусто — наибольшая при заданной мощности'
            : `Задана по линиям: uplink × downlink = ${byLegs.toLocaleString('ru-RU', { maximumFractionDigits: 4 })} %`
        }
        info="Число — жёсткое требование: расчёт даёт ровно его, оно делится между Uplink и Downlink так, что произведение равно этому числу. Пусто — ищется максимальная доступность при заданной мощности uplink. Погода — из карт ITU-R по координатам станций."
        {...flat(props, 'overall_availability_pct')}
      />
      <ChoiceField
        label="Версия карты дождя (R0.01)"
        value={form.rainfall_map}
        choices={RAINFALL_CHOICES}
        onChange={(rainfall_map) => update({ rainfall_map })}
        info="Карты дают разную интенсивность дождя в одной точке. SatMaster Pro работает по P.837-6: на 99.99 % разница в мощности между картами может достигать десятков процентов. P.837-8 (09/2025) пока не поддерживается: библиотека itur 0.4.0 её не содержит."
      />
      {full && (
        <>
          <NumberField label="Доступность uplink" unit="%" hint="AUTO: делится оптимально" {...flat(props, 'uplink_availability_pct')} />
          <NumberField
            label="Доступность downlink"
            unit="%"
            hint="AUTO: по общей"
            info="Как в SatMaster: если заданы uplink и downlink, общая доступность равна их произведению, а поле «Общая» не используется. С одной из них и общей вторая находится сама."
            {...flat(props, 'downlink_availability_pct')}
          />
        </>
      )}
    </fieldset>
  )
}

function SatelliteFields(props: BaseProps & { full: boolean }) {
  const { form, update, full } = props
  const [status, setStatus] = useState<string | null>(null)
  const remember = async () => {
    try {
      await saveSatelliteProfile(Number(form.satellite_id), profileFromForm(form))
      setStatus(`Параметры транспондера «${form.satellite_name}» сохранены в базе: при выборе этого спутника они подставятся.`)
    } catch (e) {
      setStatus(e instanceof Error ? e.message : String(e))
    }
  }
  const forget = async () => {
    try {
      await deleteSatelliteProfile(Number(form.satellite_id))
      setStatus(`Сохранённые параметры «${form.satellite_name}» удалены из базы.`)
    } catch (e) {
      setStatus(e instanceof Error ? e.message : String(e))
    }
  }
  return (
    <fieldset className="card">
      <legend>Спутник и транспондер</legend>
      <SatellitePicker
        label="Спутник (из каталога)"
        onPick={(satellite_longitude, satellite) => {
          update({
            satellite_longitude,
            satellite_id: String(satellite.id),
            satellite_name: satellite.name,
            ...applySatelliteProfile(satellite.profile),
          })
          setStatus(
            satellite.profile
              ? `Параметры «${satellite.name}» взяты из базы: долгота и данные транспондера подставлены. Проверьте их, если спутник менялся.`
              : `«${satellite.name}»: подставлена только долгота — параметров транспондера в базе нет. Введите их, затем сохраните кнопкой ниже.`,
          )
        }}
      />
      {status && <p className="hint">{status}</p>}
      <CoordinateField label="Долгота спутника" axis="lon" required {...flat(props, 'satellite_longitude')} />
      <NumberField label="SFD reference" unit="дБВт/м²" required {...flat(props, 'sfd_reference_dbw_m2')} />
      <NumberField label="G/T спутника в точке uplink (Receive G/T)" unit="дБ/К" required {...flat(props, 'g_over_t_uplink_db_k')} />
      <NumberField label="EIRP насыщения в точке downlink" unit="дБВт" required {...flat(props, 'eirp_saturation_dbw')} />
      <NumberField label="Полоса транспондера" unit="МГц" required {...flat(props, 'bandwidth_mhz')} />
      {form.satellite_id !== '' && (
        <div className="actions">
          <button type="button" className="secondary" onClick={remember}>Запомнить параметры для «{form.satellite_name}»</button>
          <button type="button" className="secondary" onClick={forget}>Забыть сохранённые</button>
        </div>
      )}
      {full && (
        <>
          <SelectField label="Усилитель транспондера" info="LTWTA — TWTA с линеаризатором." value={form.transponder_type} options={TRANSPONDER_TYPES} autoLabel="AUTO (TWTA)" onChange={(transponder_type) => update({ transponder_type })} />
          <NumberField label="G/T reference" unit="дБ/К" hint="AUTO: 0" {...flat(props, 'g_over_t_reference_db_k')} />
          <NumberField label="Attenuator pad (gain step)" unit="дБ" hint="AUTO: 0" {...flat(props, 'attenuator_pad_db')} />
          <NumberField label="Input back-off total" unit="дБ" hint="AUTO: по характеристике усилителя" info={OPERATING_POINT_INFO} {...flat(props, 'ibo_total_db')} />
          <NumberField label="Output back-off total" unit="дБ" hint="AUTO: 3 дБ при нескольких несущих" info={OPERATING_POINT_INFO} {...flat(props, 'obo_total_db')} />
          <CheckboxField
            label="Подбирать рабочую точку по линии (PEB = BW)"
            info="Доля мощности несущей приравнивается доле её полосы, поэтому PEB всегда равен BW (не глубже OBO 6 дБ). Снято (по умолчанию) — как в SatMaster: фиксированная точка методики, PEB следует из линии."
            checked={form.balanced}
            onChange={(balanced) => update({ balanced })}
          />
          <NumberField
            label="Несущих в транспондере"
            hint="AUTO: по занятой полосе"
            info="Несущая с выделенной полосой не меньше 90 % транспондера — одна (вся мощность транспондера её); иначе в транспондере есть и другие, и C/IM считается по закону усилителя. Заданное число несущих при пустых мощности и доступности — план загрузки: каждая из N несущих берёт 1/N мощности транспондера, мощность uplink следует из рабочей точки, а доступность ищется наибольшая."
            {...flat(props, 'carriers')}
          />
          <NumberField label="C/IM транспондера" unit="дБ" hint="AUTO: как SatMaster — по типу усилителя, IBO и диапазону" info="Закон снят по отчётам SatMaster (C/IM AUTO). У TWTA и SSPA он одинаков в C и Ku, у LTWTA в Ku выше: при IBO 5 дБ — 17.04 в C и 18.62 в Ku. У одной несущей интермодуляции нет (см. галочку ниже). Задайте C/IM по данным спутника, если они есть." {...flat(props, 'c_over_im_db')} />
          <CheckboxField
            label="C/IM падает с замиранием на uplink"
            info="Консервативно: остальные несущие не замирают, шум интермодуляции прежний, как в примере ETSI TR 102 376-1. Снято — как у SatMaster: C/IM постоянен во всех случаях (верно, когда все несущие замирают вместе)."
            checked={form.c_over_im_falls_with_fade}
            onChange={(c_over_im_falls_with_fade) => update({ c_over_im_falls_with_fade })}
          />
          <CheckboxField
            label="C/IM и у одной несущей (как SatMaster)"
            info="Отмечено (по умолчанию) — как SatMaster: и единственной несущей считается C/IM по закону усилителя (её собственные искажения; в отчёте 92 это 15.81 дБ). Снято — уточнение программы: у одной несущей C/IM нет, её нелинейность учитывает предел ModCod по замерам EBU."
            checked={form.c_over_im_for_lone_carrier}
            onChange={(c_over_im_for_lone_carrier) => update({ c_over_im_for_lone_carrier })}
          />
        </>
      )}
    </fieldset>
  )
}

/** Отладка быстрого расчёта: то, что обычно выбирается автоматически (в полном виде эти поля — в своих блоках). */
function DebugFields(props: BaseProps) {
  const { form, update } = props
  const site = (key: 'uplink' | 'downlink', field: 'coupling_loss_db' | 'mispoint_loss_db') => ({
    value: form[key][field],
    onChange: (value: string) => update({ [key]: { ...form[key], [field]: value } } as Partial<BudgetForm>),
  })
  return (
    <details className="card debug-block">
      <summary>Отладка (на время сверки с SatMaster)</summary>
      <p className="hint">
        Обычно подбираются автоматически. Для полной сверки с SatMaster вводите данные во вкладке «Бюджет линии»: там есть все его
        поля (тип усилителя, регулировка мощности, доступность по линиям, пилоты).
      </p>
      <NumberField label="Input back-off total (IBO транспондера)" unit="дБ" hint="AUTO: по характеристике усилителя" info={OPERATING_POINT_INFO} {...flat(props, 'ibo_total_db')} />
      <NumberField label="Output back-off total (OBO транспондера)" unit="дБ" hint="AUTO: 3 дБ при нескольких несущих" info={OPERATING_POINT_INFO} {...flat(props, 'obo_total_db')} />
      <NumberField label="Coupling loss, uplink" unit="дБ" hint="AUTO: по типу станции" info="VSAT 0.3, HUB 1.0, стандартная 0.5 дБ." {...site('uplink', 'coupling_loss_db')} />
      <NumberField label="Antenna mispoint, uplink" unit="дБ" hint="AUTO: по диаметру и диапазону" {...site('uplink', 'mispoint_loss_db')} />
      <NumberField label="Coupling loss, downlink" unit="дБ" hint="AUTO: по типу станции" info="VSAT 0.3, HUB 1.0, стандартная 0.5 дБ." {...site('downlink', 'coupling_loss_db')} />
      <NumberField label="Antenna mispoint, downlink" unit="дБ" hint="AUTO: по диаметру и диапазону" {...site('downlink', 'mispoint_loss_db')} />
      <NumberField label="System margin" unit="дБ" hint="AUTO: 1.0" {...flat(props, 'system_margin_db')} />
    </details>
  )
}

/** Быстрый расчёт: только обязательные поля, остальное — AUTO. Тот же движок, что и у полного бюджета. */
export function QuickInputs(props: BaseProps & { modems: ModemInfo[]; modcods: ModCodInfo[] }) {
  const { form, update } = props
  return (
    <div>
      <RequiredLegend />
      <div className="grid">
        <fieldset className="card">
          <legend>Uplink</legend>
          <SiteFields site={form.uplink} onChange={(uplink) => update({ uplink })} full={false} />
        </fieldset>
        <fieldset className="card">
          <legend>Downlink</legend>
          <SiteFields site={form.downlink} onChange={(downlink) => update({ downlink })} full={false} />
        </fieldset>
        <SatelliteFields {...props} full={false} />
        <CarrierFields {...props} full={false} />
        <AvailabilityFields {...props} full={false} />
        <TaskFields {...props} />
        <DebugFields {...props} />
      </div>
    </div>
  )
}

export function BudgetUplinkInputs(props: BaseProps) {
  const { form, update } = props
  return (
    <div className="grid">
      <fieldset className="card">
        <legend>Станция uplink</legend>
        <SiteFields site={form.uplink} onChange={(uplink) => update({ uplink })} full />
      </fieldset>
      <fieldset className="card">
        <legend>Усилитель (BUC / HPA)</legend>
        <ChoiceField
          label="Тип усилителя"
          value={form.hpa_type}
          choices={AMPLIFIER_TYPES.map((t) => [t, t] as [string, string])}
          autoLabel="AUTO (SSPA)"
          info="Определяет, как output back-off связан с input back-off."
          onChange={(hpa_type) => update({ hpa_type })}
        />
        <NumberField label="HPA output back-off" unit="дБ" hint="AUTO: 0 (одна несущая на HPA) / 1 (несколько)" info="Как в методике и у SatMaster, для любого ModCod. TWTA для 16APSK и выше обычно требует больше (EBU: около +1.6 дБ у 16APSK, +3.2 у 32APSK) — это показывает примечание в отчёте; задайте значение, чтобы учесть. Не повторяйте отступ, уже заложенный в характеристике передатчика." {...flat(props, 'hpa_output_backoff_db')} />
        <NumberField label="Доступная регулировка мощности (power control)" unit="дБ" hint="AUTO: 0" {...flat(props, 'power_control_db')} />
        <NumberField label="Несущих на HPA" hint="AUTO: 1" {...flat(props, 'carriers_per_hpa')} />
        <NumberField label="HPA C/IMo" unit="дБ·Гц" hint="AUTO: 140 (методика)" {...flat(props, 'hpa_c_over_imo_dbhz')} />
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
        <SiteFields site={form.downlink} onChange={(downlink) => update({ downlink })} full />
      </fieldset>
      <fieldset className="card">
        <legend>Шум приёмника</legend>
        <NumberField label="Шум антенны (ясное небо)" unit="К" hint="AUTO: как SatMaster — небо по газам ITU-R + земля" info="Небо: 275·(1 − 1/L) К по поглощению в газах ITU-R для места станции; земля и перелив: 90·(1 − КПД) К по КПД приёмной антенны. Так считает SatMaster Pro (сверено по 11 его отчётам, расхождение до 0.4 К)." {...flat(props, 'antenna_noise_temperature_k')} />
        <ChoiceField
          label="LNB задан как"
          value={form.lnb_kind}
          choices={[['noise_figure', 'шум-фактор, дБ'], ['temperature', 'шумовая температура, К']]}
          onChange={(lnb_kind) => update({ lnb_kind: lnb_kind as BudgetForm['lnb_kind'] })}
        />
        <NumberField label={form.lnb_kind === 'noise_figure' ? 'Шум-фактор LNB' : 'Температура LNB'} unit={form.lnb_kind === 'noise_figure' ? 'дБ' : 'К'} hint="AUTO: C 0.5 дБ, Ku 1.0 дБ" info="Оборудование неизвестно: типичные значения 0.3–0.4 и 0.8–0.9 дБ с небольшим запасом." {...flat(props, 'lnb_value')} />
        <NumberField label="Опорная температура T0" unit="К" hint="AUTO: 290" {...flat(props, 'reference_temperature_k')} />
        <NumberField label="Средняя радиационная температура дождя" unit="К" hint="AUTO: приземная температура по ITU-R P.1510" {...flat(props, 'mean_radiating_temperature_k')} />
      </fieldset>
      <DensityFields title="Помехи (downlink)" value={form.downlink_density} onChange={(downlink_density) => update({ downlink_density })} />
    </div>
  )
}

/** Полный вид: общие данные (спутник, несущая, доступность, задача), затем вкладки Uplink / Downlink. */
export function BudgetGeneralInputs(props: BaseProps & { modems: ModemInfo[]; modcods: ModCodInfo[] }) {
  return (
    <div>
      <RequiredLegend />
      <div className="grid">
        <TaskFields {...props} />
        <SatelliteFields {...props} full />
        <CarrierFields {...props} full />
        <AvailabilityFields {...props} full />
        <NeighbourFields {...props} />
      </div>
    </div>
  )
}
