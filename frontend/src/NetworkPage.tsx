import { useEffect, useState, type FormEvent } from 'react'
import { ActionBar, StaleNotice } from './ActionBar'
import { submitOnCtrlEnter } from './formKeys'
import { calculateNetwork, fetchModCods, fetchModems } from './api'
import { CitySearch } from './CatalogPickers'
import { RAINFALL_CHOICES, ROLL_OFFS, STANDARDS, STATION_TYPE_CHOICES, TRANSPONDER_TYPES } from './budgetForm'
import { ChoiceField, CoordinateField, NumberField, SelectField } from './Field'
import {
  MESH_MODE_CHOICES,
  OUTBOUND_MODE_CHOICES,
  TASK_CHOICES,
  TOPOLOGY_CHOICES,
  defaultNetworkForm,
  emptyLink,
  emptyStation,
  meshPairLinks,
  rateLabel,
  toNetworkRequest,
  type NetworkForm,
  type NetworkLinkForm,
  type NetworkStationForm,
} from './networkForm'
import { NetworkReport } from './NetworkReport'
import type { MeshMode, NetworkResponse, Topology } from './networkTypes'
import type { ModCodInfo, ModemInfo } from './types'

interface NetworkPageProps {
  form: NetworkForm
  onFormChange: (form: NetworkForm) => void
  response: NetworkResponse | null
  /** Форма изменилась после расчёта: показанный результат относится к прежним данным. */
  stale?: boolean
  onResponse: (response: NetworkResponse | null, calculatedFor?: NetworkForm) => void
}

function StationFields({
  title,
  station,
  onChange,
  onRemove,
}: {
  title: string
  station: NetworkStationForm
  onChange: (station: NetworkStationForm) => void
  onRemove?: () => void
}) {
  const text = (key: keyof NetworkStationForm) => ({ value: station[key], onChange: (value: string) => onChange({ ...station, [key]: value }) })
  return (
    <fieldset className="card">
      <legend>
        {title}
        {onRemove && (
          <button type="button" className="secondary station-remove" onClick={onRemove}>
            Удалить
          </button>
        )}
      </legend>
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

function modcodChoices(modcods: ModCodInfo[], chosen: string): [string, string][] {
  const choices: [string, string][] = modcods.map((m) => [`${m.modulation} ${m.fec_rate}`, `${m.modulation} ${m.fec_rate} (η ${m.spectral_efficiency.toFixed(3)})`])
  if (chosen !== '' && !choices.some(([value]) => value === chosen)) choices.push([chosen, chosen])
  return choices
}

function LinkFields({
  title,
  link,
  form,
  modcods,
  onChange,
  pairOptions,
  onRemove,
}: {
  title: string
  link: NetworkLinkForm
  form: NetworkForm
  modcods: ModCodInfo[]
  onChange: (link: NetworkLinkForm) => void
  pairOptions?: string[]
  onRemove?: () => void
}) {
  const rollOffs = ROLL_OFFS[form.standard] ?? ROLL_OFFS['DVB-S2']
  return (
    <fieldset className="card">
      <legend>
        {title}
        {onRemove && (
          <button type="button" className="secondary station-remove" onClick={onRemove}>
            Удалить
          </button>
        )}
      </legend>
      {pairOptions && (
        <>
          <SelectField
            label="От станции (передатчик)"
            required
            value={link.source}
            options={pairOptions}
            autoLabel="— выберите станцию —"
            onChange={(source) => onChange({ ...link, source })}
          />
          <SelectField
            label="К станции (приёмник)"
            required
            value={link.destination}
            options={pairOptions}
            autoLabel="— выберите станцию —"
            onChange={(destination) => onChange({ ...link, destination })}
          />
        </>
      )}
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
        choices={modcodChoices(modcods, link.modcod)}
        autoLabel="AUTO (balanced: bandwidth and power)"
        onChange={(modcod) => onChange({ ...link, modcod })}
        info="AUTO — комбинация ModCod обоих направлений, которая занимает меньше всего лимитирующего ресурса (полосы или мощности); у одного направления может быть больше полосы, у другого — мощности."
      />
      <SelectField label="Roll-off" value={link.roll_off} options={rollOffs} autoLabel="AUTO (0.20)" onChange={(roll_off) => onChange({ ...link, roll_off })} />
      <NumberField label="Доступность направления" unit="%" hint="Пусто — общая доступность сети" value={link.availability_pct} onChange={(availability_pct) => onChange({ ...link, availability_pct })} />
    </fieldset>
  )
}

/** The shared star outbound HUB → *: the rate for the CCM mode, the symbol rate / occupied bandwidth for the ACM mode. */
function OutboundFields({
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
  const rollOffs = ROLL_OFFS[form.standard] ?? ROLL_OFFS['DVB-S2']
  const acm = link.mode === 'ACM'
  return (
    <fieldset className="card">
      <legend>{title}</legend>
      <ChoiceField
        label="Режим outbound"
        required
        value={acm ? 'ACM' : 'CCM'}
        choices={OUTBOUND_MODE_CHOICES}
        onChange={(mode) => onChange({ ...link, mode })}
        info="CCM — один ModCod, который с запасом закрывает худший remote (таблица направлений как обычно). ACM — несущая одна, но ModCod выбирается под каждый remote: в таблице результата пиковый и гарантированный ModCod и пропускная способность."
      />
      {!acm && (
        <NumberField
          label="Информационная скорость"
          unit="Мбит/с"
          required
          hint="Общая несущая HUB → все remotes; в транспондере занимает место один раз"
          info="Одна несущая принимается всеми remotes одновременно, поэтому в загрузке транспондера исходящий поток считается один раз (нужна мощность худшего remote)."
          value={link.rate_mbps}
          onChange={(rate_mbps) => onChange({ ...link, rate_mbps })}
        />
      )}
      {acm && (
        <>
          <NumberField
            label="Символьная скорость"
            unit="Мсимв/с"
            required={link.occupied_bandwidth_mhz.trim() === ''}
            hint="Скорость общей несущей; программа подберёт под каждый remote ModCod от погоды"
            value={link.symbol_rate_msps}
            onChange={(symbol_rate_msps) => onChange({ ...link, symbol_rate_msps })}
          />
          <NumberField
            label="Занимаемая полоса"
            unit="МГц"
            hint="Альтернатива символьной скорости: укажите одно из двух"
            value={link.occupied_bandwidth_mhz}
            onChange={(occupied_bandwidth_mhz) => onChange({ ...link, occupied_bandwidth_mhz })}
          />
        </>
      )}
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
        choices={modcodChoices(modcods, link.modcod)}
        autoLabel="AUTO (закрывает каждый remote)"
        onChange={(modcod) => onChange({ ...link, modcod })}
        info="CCM: AUTO — самый спектрально эффективный ModCod, который закрывает все remotes. ACM: AUTO не нужен, ModCod подбирается программой под каждый remote."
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

  const isStar = form.topology === 'star'
  const isCnc = form.topology === 'cnc'
  const isMesh = form.topology === 'mesh'
  const meshViaHub = isMesh && form.mesh_mode === 'via_hub'
  const stationNames = form.stations.map((s) => s.name.trim()).filter((name) => name !== '')
  const hubName = stationNames.includes(form.hub.trim()) ? form.hub.trim() : (form.stations[0]?.name.trim() ?? '')

  const ensureRemotes = (stations: NetworkStationForm[], hub: string, mode: MeshMode): NetworkStationForm[] => {
    if (mode !== 'via_hub') return stations
    const result = [...stations]
    while (result.filter((s) => s.name.trim() !== hub).length < 2) {
      const base = result[result.length - 1] ?? emptyStation({})
      const names = result.map((s) => s.name.trim())
      let n = result.length
      while (names.includes(`R${n}`)) n += 1
      result.push({ ...base, name: `R${n}`, antenna_diameter_m: base.antenna_diameter_m || '0.9' })
    }
    return result
  }

  const changeTopology = (topology: Topology) => {
    if (topology === 'cnc') {
      const a = form.stations[0] ?? emptyStation({ name: 'A' })
      const fallback = emptyStation({ name: 'B', latitude: '6.0N', longitude: '37.0E', antenna_diameter_m: '0.9' })
      const b = { ...(form.stations[1] ?? fallback), tx_frequency_ghz: a.tx_frequency_ghz, rx_frequency_ghz: a.rx_frequency_ghz }
      const first = form.links[0] ?? emptyLink({ rate_mbps: '4' })
      const second = form.links[1] ?? emptyLink({ rate_mbps: '2' })
      update({
        topology: 'cnc',
        stations: [a, b],
        links: [
          { ...emptyLink(), modcod: first.modcod, standard: first.standard, rate_mbps: first.rate_mbps || '4', roll_off: first.roll_off },
          { ...emptyLink(), modcod: second.modcod, standard: second.standard, rate_mbps: second.rate_mbps || '2', roll_off: second.roll_off },
        ],
        ...(form.task === 'fill_transponder' ? { task: 'rates_given' } : {}),
      })
      return
    }
    if (topology !== 'mesh') {
      const links = form.links.length < 2 ? [...form.links, emptyLink({ rate_mbps: '2' })] : form.links
      update({ topology, links })
      return
    }
    const stations = ensureRemotes(form.stations, hubName, form.mesh_mode)
    const template = form.links[0] ?? emptyLink({ rate_mbps: '2' })
    update({ topology: 'mesh', hub: hubName, stations, links: meshPairLinks(stations, form.mesh_mode, hubName, template) })
  }

  const changeMeshMode = (mode: MeshMode) => {
    const meshMode: MeshMode = mode === 'via_hub' ? 'via_hub' : 'one_hop'
    const stations = ensureRemotes(form.stations, hubName, meshMode)
    const template = form.links[0] ?? emptyLink({ rate_mbps: '2' })
    update({
      mesh_mode: meshMode,
      hub: hubName,
      stations,
      links: meshPairLinks(stations, meshMode, hubName, template),
      ...(meshMode === 'via_hub' && form.task === 'fill_transponder' ? { task: 'rates_given' } : {}),
    })
  }

  const changeMeshHub = (hub: string) => {
    const kept = form.links.filter((l) => l.source !== hub && l.destination !== hub)
    const links = kept.length > 0 ? kept : meshPairLinks(form.stations, 'via_hub', hub, form.links[0] ?? emptyLink({ rate_mbps: '2' }))
    update({ hub, links })
  }

  const addMeshStation = () => {
    const names = form.stations.map((s) => s.name.trim())
    let n = form.stations.length + 1
    while (names.includes(`VSAT-${n}`)) n += 1
    const base = form.stations[form.stations.length - 1]
    update({ stations: [...form.stations, base ? { ...base, name: `VSAT-${n}` } : emptyStation({ name: `VSAT-${n}` })] })
  }

  const removeMeshStation = (index: number) => {
    const removed = form.stations[index]?.name.trim()
    const links = form.links.filter((l) => l.source.trim() !== removed && l.destination.trim() !== removed)
    update({ stations: form.stations.filter((_, i) => i !== index), links })
  }

  const addMeshPair = () => {
    const endpoints = meshViaHub ? stationNames.filter((name) => name !== hubName) : stationNames
    const source = endpoints[0] ?? ''
    const destination = endpoints.find((name) => name !== source) ?? ''
    const template = form.links[0] ?? emptyLink({ rate_mbps: '2' })
    update({ links: [...form.links, { ...template, source, destination }] })
  }
  const setStation = (index: number, station: NetworkStationForm) => update({ stations: form.stations.map((s, i) => (i === index ? station : s)) })
  const setLink = (index: number, link: NetworkLinkForm) => update({ links: form.links.map((l, i) => (i === index ? link : l)) })
  const linkModcods = (link: NetworkLinkForm) => modcods[link.standard || form.standard] ?? []
  // the remotes of the star (all the stations except the HUB) and the index of the inbound link of each: links[1 + i]
  const remoteIndexes = form.stations.map((_, i) => i).filter((i) => form.stations[i].name.trim() !== hubName)
  const addRemote = () =>
    update({
      stations: [...form.stations, emptyStation({ name: `VSAT-${remoteIndexes.length + 1}` })],
      links: [...form.links, emptyLink({ rate_mbps: '2' })],
    })
  const removeRemote = (stationIndex: number) => {
    const at = remoteIndexes.indexOf(stationIndex)
    update({
      stations: form.stations.filter((_, i) => i !== stationIndex),
      links: form.links.filter((_, i) => i !== at + 1),
    })
  }

  const setCncStation = (index: number, station: NetworkStationForm) =>
    update({
      stations: form.stations.map((s, i) =>
        i === index ? station : { ...s, tx_frequency_ghz: station.tx_frequency_ghz, rx_frequency_ghz: station.rx_frequency_ghz },
      ),
    })

  const [a, b] = form.stations
  const p2pNames = [a?.name.trim() || 'A', b?.name.trim() || 'B']

  return (
    <div>
      <form onSubmit={onSubmit} onKeyDown={submitOnCtrlEnter} className="no-print">
        <div className="grid">
          <fieldset className="card">
            <legend>Топология и задача</legend>
            <ChoiceField
              label="Топология"
              required
              value={form.topology}
              choices={TOPOLOGY_CHOICES}
              onChange={(topology) => changeTopology(topology as Topology)}
              info="Звезда: HUB вещает одну общую несущую на все remotes, каждый remote передаёт на HUB. CnC: две несущие на одной частоте делят полосу транспондера (полоса считается один раз, цена — деградация по CDM-760); частоты Tx/Rx у станций A и B синхронизируются автоматически, с одним направлением считается обычный бюджет без CnC. Mesh: пары удалённых станций напрямую (один хоп) или через HUB (два независимых хопа)."
            />
            {isStar && (
              <ChoiceField
                label="HUB (центр звезды)"
                required
                value={stationNames.includes(form.hub.trim()) ? form.hub.trim() : ''}
                choices={stationNames.map((name) => [name, name])}
                autoLabel="— выберите станцию —"
                onChange={(hub) => update({ hub })}
                info="Станция, которая вещает outbound и принимает все inbound. Остальные станции — remotes."
              />
            )}
            {isMesh && (
              <ChoiceField
                label="Режим mesh"
                required
                value={form.mesh_mode}
                choices={MESH_MODE_CHOICES}
                onChange={(mode) => changeMeshMode(mode as MeshMode)}
                info="Один хоп: каждая пара — обычный бюджет между малыми антеннами, загрузка при K одновременных несущих. Через HUB: два независимых хопа, HUB демодулирует и модулирует заново (шум не накапливается); запас пары — минимум хопов, доступность — произведение, задержка — сумма четырёх путей земля–спутник, скорость — минимум."
              />
            )}
            {meshViaHub && (
              <ChoiceField
                label="HUB (ретранслятор mesh)"
                required
                value={stationNames.includes(form.hub.trim()) ? form.hub.trim() : ''}
                choices={stationNames.map((name) => [name, name])}
                autoLabel="— выберите станцию —"
                onChange={changeMeshHub}
                info="HUB принимает inbound от отправителя и передаёт свой outbound приёмнику. Пары в форме задаются между остальными станциями (remote → remote)."
              />
            )}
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
              info={
                isStar
                  ? 'Звезда пока считается только по заданным скоростям (A): исходящая — общая, входящие — свои у каждого remote.'
                  : isCnc
                    ? 'CnC пока считается только по заданным скоростям (A): скорости направлений задаются в карточках направлений.'
                    : meshViaHub
                    ? 'Mesh через HUB считается по заданным скоростям (A). Для задачи B (заполнение полосы) выберите режим «Один хоп».'
                    : undefined
              }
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

          {isStar ? (
            <>
              {form.stations.map((station, i) =>
                station.name.trim() === hubName ? (
                  <StationFields key={`hub-${i}`} title={`HUB (центр звезды): ${hubName}`} station={station} onChange={(s) => setStation(i, s)} />
                ) : null,
              )}
              {remoteIndexes.map((stationIndex, remoteNumber) => (
                <StationFields
                  key={`remote-${stationIndex}`}
                  title={`Remote ${remoteNumber + 1}: ${form.stations[stationIndex].name.trim() || `remote ${remoteNumber + 1}`}`}
                  station={form.stations[stationIndex]}
                  onChange={(s) => setStation(stationIndex, s)}
                  onRemove={remoteIndexes.length > 1 ? () => removeRemote(stationIndex) : undefined}
                />
              ))}
              {form.links[0] && (
                <OutboundFields title={`Направление ${hubName || 'HUB'} → * (outbound, общая несущая)`} link={form.links[0]} form={form} modcods={linkModcods(form.links[0])} onChange={(l) => setLink(0, l)} />
              )}
              {remoteIndexes.map((stationIndex, i) => (
                <LinkFields
                  key={`inbound-${stationIndex}`}
                  title={`Направление ${form.stations[stationIndex].name.trim() || `remote ${i + 1}`} → ${hubName || 'HUB'} (inbound, SCPC)`}
                  link={form.links[i + 1] ?? emptyLink({ rate_mbps: '2' })}
                  form={form}
                  modcods={linkModcods(form.links[i + 1] ?? emptyLink())}
                  onChange={(l) => setLink(i + 1, l)}
                />
              ))}
            </>
          ) : isCnc ? (
            <>
              {a && (
                <StationFields
                  title={`Станция A: ${p2pNames[0]}`}
                  station={a}
                  onChange={(s) => setCncStation(0, s)}
                />
              )}
              {b && (
                <StationFields
                  title={`Станция B: ${p2pNames[1]}`}
                  station={b}
                  onChange={(s) => setCncStation(1, s)}
                />
              )}
              {form.links[0] && (
                <LinkFields
                  title={`Направление ${p2pNames[0]} → ${p2pNames[1]} (CnC)`}
                  link={form.links[0]}
                  form={form}
                  modcods={linkModcods(form.links[0])}
                  onChange={(l) => setLink(0, l)}
                />
              )}
              {form.links[1] && (
                <LinkFields
                  title={`Направление ${p2pNames[1]} → ${p2pNames[0]} (CnC)`}
                  link={form.links[1]}
                  form={form}
                  modcods={linkModcods(form.links[1])}
                  onChange={(l) => setLink(1, l)}
                  onRemove={form.links.length > 1 ? () => update({ links: [form.links[0]] }) : undefined}
                />
              )}
            </>
          ) : isMesh ? (
            <>
              {form.stations.map((station, i) => (
                <StationFields
                  key={`station-${i}`}
                  title={
                    meshViaHub && station.name.trim() === hubName
                      ? `HUB (ретранслятор): ${hubName}`
                      : meshViaHub
                        ? `Remote: ${station.name.trim() || `станция ${i + 1}`}`
                        : `Станция ${i + 1}: ${station.name.trim() || `узел ${i + 1}`}`
                  }
                  station={station}
                  onChange={(s) => setStation(i, s)}
                  onRemove={form.stations.length > 2 ? () => removeMeshStation(i) : undefined}
                />
              ))}
              {form.links.map((l, i) => (
                <LinkFields
                  key={`pair-${i}`}
                  title={`Пара ${l.source.trim() || '?'} → ${l.destination.trim() || '?'}`}
                  link={l}
                  form={form}
                  modcods={linkModcods(l)}
                  onChange={(next) => setLink(i, next)}
                  pairOptions={meshViaHub ? stationNames.filter((name) => name !== form.hub.trim()) : stationNames}
                  onRemove={form.links.length > 1 ? () => update({ links: form.links.filter((_, j) => j !== i) }) : undefined}
                />
              ))}
            </>
          ) : (
            <>
              {a && <StationFields title="Станция 1" station={a} onChange={(s) => setStation(0, s)} />}
              {b && <StationFields title="Станция 2" station={b} onChange={(s) => setStation(1, s)} />}
              {form.links[0] && <LinkFields title={`Направление ${p2pNames[0]} → ${p2pNames[1]}`} link={form.links[0]} form={form} modcods={linkModcods(form.links[0])} onChange={(l) => setLink(0, l)} />}
              {form.links[1] && <LinkFields title={`Направление ${p2pNames[1]} → ${p2pNames[0]}`} link={form.links[1]} form={form} modcods={linkModcods(form.links[1])} onChange={(l) => setLink(1, l)} />}
            </>
          )}
        </div>
        {isStar && (
          <button type="button" className="secondary add-remote no-print" onClick={addRemote}>
            + Добавить remote
          </button>
        )}
        {isCnc && form.links.length < 2 && (
          <button
            type="button"
            className="secondary no-print"
            onClick={() => update({ links: [...form.links, emptyLink({ rate_mbps: '2' })] })}
          >
            + Добавить обратное направление ({p2pNames[1]} → {p2pNames[0]})
          </button>
        )}
        {isMesh && (
          <>
            <button type="button" className="secondary no-print" onClick={addMeshStation}>
              + Добавить станцию
            </button>{' '}
            <button type="button" className="secondary no-print" onClick={addMeshPair}>
              + Добавить пару
            </button>
          </>
        )}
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
