import { useEffect, useState, type FormEvent } from 'react'
import { ActionBar, StaleNotice } from './ActionBar'
import { submitOnCtrlEnter } from './formKeys'
import { calculateNetwork, fetchModCods, fetchModems } from './api'
import { CitySearch } from './CatalogPickers'
import { RAINFALL_CHOICES, ROLL_OFFS, STANDARDS, STATION_TYPE_CHOICES, TRANSPONDER_TYPES } from './budgetForm'
import { ChoiceField, CoordinateField, NumberField, SelectField } from './Field'
import {
  TASK_CHOICES,
  defaultNetworkForm,
  rateLabel,
  toNetworkRequest,
  type NetworkForm,
  type NetworkLinkForm,
  type NetworkStationForm,
} from './networkForm'
import { NetworkReport } from './NetworkReport'
import type { NetworkResponse } from './networkTypes'
import type { ModCodInfo, ModemInfo } from './types'

interface NetworkPageProps {
  form: NetworkForm
  onFormChange: (form: NetworkForm) => void
  response: NetworkResponse | null
  /** Форма изменилась после расчёта: показанный результат относится к прежним данным. */
  stale?: boolean
  onResponse: (response: NetworkResponse | null, calculatedFor?: NetworkForm) => void
}

const TOPOLOGY_CHOICES: [string, string][] = [['point_to_point', 'Точка–точка (дуплекс через один транспондер)']]

function StationFields({
  title,
  station,
  onChange,
}: {
  title: string
  station: NetworkStationForm
  onChange: (station: NetworkStationForm) => void
}) {
  const text = (key: keyof NetworkStationForm) => ({ value: station[key], onChange: (value: string) => onChange({ ...station, [key]: value }) })
  return (
    <fieldset className="card">
      <legend>{title}</legend>
      <CitySearch onPick={(latitude, longitude) => onChange({ ...station, latitude, longitude })} />
      <label className="field">
        <span className="field-label">
          Название<span className="required"> *</span>
        </span>
        <input type="text" value={station.name} onChange={(e) => onChange({ ...station, name: e.target.value })} />
      </label>
      <CoordinateField label="Широта" axis="lat" required {...text('latitude')} />
      <CoordinateField label="Долгота" axis="lon" required {...text('longitude')} />
      <NumberField label="Диаметр антенны" unit="м" required {...text('antenna_diameter_m')} />
      <NumberField label="Частота передачи (uplink)" unit="ГГц" required {...text('tx_frequency_ghz')} />
      <NumberField label="Частота приёма (downlink)" unit="ГГц" required {...text('rx_frequency_ghz')} />
      <NumberField
        label="Максимальный BUC (лимит мощности)"
        unit="Вт"
        hint="Пусто — без лимита"
        info="Влияет только на подбор: ModCod и скорости выбираются так, чтобы станция не требовала больше. Заданные ModCod и мощность считаются как есть, превышение — предупреждение. Нужная мощность и самый большой BUC сети — в итогах."
        {...text('max_hpa_power_w')}
      />
      <details className="debug-block">
        <summary>Дополнительно (иначе AUTO)</summary>
        <ChoiceField label="Тип станции" value={station.station_type} choices={STATION_TYPE_CHOICES} autoLabel="AUTO (VSAT)" onChange={(v) => onChange({ ...station, station_type: v })} />
        <NumberField label="Мощность HPA (BUC)" unit="Вт" hint="Пусто — мощность подбирается минимальной; задана — считается запас" {...text('hpa_power_w')} />
      </details>
    </fieldset>
  )
}

function LinkFields({
  title,
  link,
  form,
  modcods,
  onChange,
}: {
  title: string
  link: NetworkLinkForm
  form: NetworkForm
  modcods: ModCodInfo[]
  onChange: (link: NetworkLinkForm) => void
}) {
  const choices: [string, string][] = modcods.map((m) => [`${m.modulation} ${m.fec_rate}`, `${m.modulation} ${m.fec_rate} (η ${m.spectral_efficiency.toFixed(3)})`])
  if (link.modcod !== '' && !choices.some(([value]) => value === link.modcod)) choices.push([link.modcod, link.modcod])
  const rollOffs = ROLL_OFFS[form.standard] ?? ROLL_OFFS['DVB-S2']
  return (
    <fieldset className="card">
      <legend>{title}</legend>
      <NumberField
        label={rateLabel(form.task)}
        unit={form.task === 'rates_given' ? 'Мбит/с' : undefined}
        required
        hint={form.task === 'fill_transponder' ? 'Скорости найдёт программа; здесь только их соотношение (например 2 и 1)' : undefined}
        value={link.rate_mbps}
        onChange={(rate_mbps) => onChange({ ...link, rate_mbps })}
      />
      <SelectField
        label="Стандарт"
        value={link.standard}
        options={STANDARDS}
        autoLabel={`По умолчанию (${form.standard})`}
        onChange={(standard) => onChange({ ...link, standard, modcod: '', roll_off: link.roll_off })}
      />
      <ChoiceField
        label="ModCod"
        value={link.modcod}
        choices={choices}
        autoLabel="AUTO (balanced: bandwidth and power)"
        onChange={(modcod) => onChange({ ...link, modcod })}
        info="AUTO — комбинация ModCod обоих направлений, которая занимает меньше всего лимитирующего ресурса (полосы или мощности); у одного направления может быть больше полосы, у другого — мощности."
      />
      <SelectField label="Roll-off" value={link.roll_off} options={rollOffs} autoLabel="AUTO (0.20)" onChange={(roll_off) => onChange({ ...link, roll_off })} />
      <NumberField label="Доступность направления" unit="%" hint="Пусто — общая доступность сети" value={link.availability_pct} onChange={(availability_pct) => onChange({ ...link, availability_pct })} />
    </fieldset>
  )
}

/** Сеть: топология, данные станций и направлений; программа сама подбирает балансную по полосе и мощности линию и показывает таблицу по направлениям. */
export function NetworkPage({ form, onFormChange, response, stale = false, onResponse }: NetworkPageProps) {
  const [modems, setModems] = useState<ModemInfo[]>([])
  const [modcods, setModcods] = useState<Record<string, ModCodInfo[]>>({})
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const update = (change: Partial<NetworkForm>) => onFormChange({ ...form, ...change })
  const text = (key: keyof NetworkForm) => ({ value: String(form[key]), onChange: (value: string) => update({ [key]: value } as Partial<NetworkForm>) })

  useEffect(() => {
    let cancelled = false
    fetchModems()
      .then((list) => !cancelled && setModems(list))
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [])

  // The ModCods of both standards (with a modem both are the modem's own): each direction may have its own standard
  useEffect(() => {
    let cancelled = false
    const modemId = form.modem_id === '' ? undefined : Number(form.modem_id)
    Promise.all(STANDARDS.map((standard) => fetchModCods(modemId, standard).then((list) => [standard, list] as const)))
      .then((lists) => !cancelled && setModcods(Object.fromEntries(lists)))
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [form.modem_id])

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setLoading(true)
    try {
      onResponse(await calculateNetwork(toNetworkRequest(form)), form)
    } catch (e) {
      onResponse(null)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  const [a, b] = form.stations
  const names = [a.name.trim() || 'A', b.name.trim() || 'B']
  const setStation = (index: 0 | 1, station: NetworkStationForm) => update({ stations: index === 0 ? [station, b] : [a, station] })
  const setLink = (index: 0 | 1, link: NetworkLinkForm) => update({ links: index === 0 ? [link, form.links[1]] : [form.links[0], link] })

  return (
    <div>
      <form onSubmit={onSubmit} onKeyDown={submitOnCtrlEnter} className="no-print">
        <div className="grid">
          <fieldset className="card">
            <legend>Топология и задача</legend>
            <ChoiceField label="Топология" required value="point_to_point" choices={TOPOLOGY_CHOICES} onChange={() => undefined} hint="Звезда, carrier-in-carrier и mesh — в разработке" />
            <NumberField
              label="Свободная полоса"
              unit="МГц"
              hint="Пусто — весь транспондер"
              info="Сеть получает ту же долю выходной мощности: её бюджет PEB в МГц равен свободной полосе; полосу и мощность занимают несущие обоих направлений вместе."
              {...text('free_bandwidth_mhz')}
            />
            <ChoiceField
              label="Задача"
              required
              value={form.task}
              choices={TASK_CHOICES}
              onChange={(task) => update({ task: task === 'fill_transponder' ? 'fill_transponder' : 'rates_given' })}
            />
          </fieldset>

          <fieldset className="card">
            <legend>Спутник и транспондер</legend>
            <CoordinateField label="Долгота спутника" axis="lon" required {...text('satellite_longitude')} />
            <NumberField label="SFD reference" unit="дБВт/м²" required {...text('sfd_reference_dbw_m2')} />
            <NumberField label="G/T спутника в точке uplink (Receive G/T)" unit="дБ/К" required {...text('g_over_t_uplink_db_k')} />
            <NumberField label="EIRP насыщения в точке downlink" unit="дБВт" required {...text('eirp_saturation_dbw')} />
            <NumberField label="Полоса транспондера" unit="МГц" required {...text('bandwidth_mhz')} />
            <SelectField label="Усилитель транспондера" value={form.transponder_type} options={TRANSPONDER_TYPES} autoLabel="AUTO (TWTA)" onChange={(transponder_type) => update({ transponder_type })} />
            <NumberField label="Output back-off total" unit="дБ" hint="AUTO: OBO 1…6 дБ по загрузке" info="Рабочая точка находится так, чтобы несущие заняли всю выделенную выходную мощность транспондера (OBO 1…6 дБ); заданная используется как есть." {...text('obo_total_db')} />
          </fieldset>

          <fieldset className="card">
            <legend>Стандарт, доступность</legend>
            <SelectField
              label="Стандарт ModCod по умолчанию"
              required
              value={form.standard}
              options={STANDARDS}
              onChange={(standard) => update({ standard })}
              info="У каждого направления можно выбрать свой. DVB-S2X включает все ModCod DVB-S2 и добавляет ещё 39 (EN 302 307-2)."
            />
            <label className="field">
              <span className="field-label">Модем</span>
              <select value={form.modem_id} onChange={(e) => update({ modem_id: e.target.value })}>
                <option value="">По умолчанию: стандарт (идеальные пороги ETSI)</option>
                {modems.map((m) => (
                  <option key={m.id} value={String(m.id)}>
                    {m.manufacturer} {m.name}
                  </option>
                ))}
              </select>
            </label>
            <NumberField label="Общая доступность (средний год)" unit="%" hint="95 – 99.99; погода из карт ITU-R" value={form.overall_availability_pct} onChange={(overall_availability_pct) => update({ overall_availability_pct })} />
            <ChoiceField label="Версия карты дождя (R0.01)" value={form.rainfall_map} choices={RAINFALL_CHOICES} onChange={(rainfall_map) => update({ rainfall_map })} />
          </fieldset>

          <StationFields title="Станция 1" station={a} onChange={(s) => setStation(0, s)} />
          <StationFields title="Станция 2" station={b} onChange={(s) => setStation(1, s)} />
          <LinkFields title={`Направление ${names[0]} → ${names[1]}`} link={form.links[0]} form={form} modcods={modcods[form.links[0].standard || form.standard] ?? []} onChange={(l) => setLink(0, l)} />
          <LinkFields title={`Направление ${names[1]} → ${names[0]}`} link={form.links[1]} form={form} modcods={modcods[form.links[1].standard || form.standard] ?? []} onChange={(l) => setLink(1, l)} />
        </div>
        <ActionBar
          loading={loading}
          label="Рассчитать сеть"
          loadingLabel="Считаю… (до 30 с)"
          missing={[]}
          onReset={() => {
            onFormChange(defaultNetworkForm)
            onResponse(null)
          }}
        />
      </form>

      {error && <pre className="error no-print">{error}</pre>}
      {response && stale && <StaleNotice />}
      {response && <NetworkReport response={response} />}
    </div>
  )
}
