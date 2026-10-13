import { useEffect, useState } from 'react'
import { fetchCountries, fetchPlaces, fetchSatellites } from './api'
import type { CountryInfo, PlaceInfo, SatelliteInfo } from './budgetTypes'
import { formatCoordinate } from './coordinates'

const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

export const formatSlot = (longitude: number) => `${Number(Math.abs(longitude).toFixed(2))}°${longitude >= 0 ? 'E' : 'W'}`

/** Выбор станции из базы: страна → город; подставляет координаты в поля станции. */
export function PlacePicker({ onPick }: { onPick: (latitude: string, longitude: string, place: PlaceInfo) => void }) {
  const [countries, setCountries] = useState<CountryInfo[]>([])
  const [iso, setIso] = useState('')
  const [places, setPlaces] = useState<PlaceInfo[]>([])
  const [query, setQuery] = useState('')
  const [chosen, setChosen] = useState('')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetchCountries()
      .then((list) => !cancelled && setCountries(list))
      .catch((e) => !cancelled && setError(message(e)))
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (iso === '') return
    let cancelled = false
    fetchPlaces(iso, query)
      .then((list) => !cancelled && setPlaces(list))
      .catch((e) => !cancelled && setError(message(e)))
    return () => {
      cancelled = true
    }
  }, [iso, query])

  const choose = (id: string) => {
    setChosen(id)
    const place = places.find((p) => String(p.id) === id)
    if (place) onPick(formatCoordinate(place.latitude_deg, 'lat'), formatCoordinate(place.longitude_deg, 'lon'), place)
  }

  return (
    <div className="picker">
      <div className="picker-row">
        <label className="field">
          <span className="field-label">Страна (из базы)</span>
          <select
            value={iso}
            onChange={(e) => {
              setIso(e.target.value)
              setPlaces([])
              setQuery('')
              setChosen('')
            }}
          >
            <option value="">— выбрать страну —</option>
            {countries.map((c) => (
              <option key={c.iso} value={c.iso}>{c.name}</option>
            ))}
          </select>
        </label>
        {iso !== '' && (
          <>
            <label className="field">
              <span className="field-label">Поиск города</span>
              <input type="text" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="часть названия" />
            </label>
            <label className="field">
              <span className="field-label">Город</span>
              <select value={chosen} onChange={(e) => choose(e.target.value)}>
                <option value="">— выбрать город ({places.length}) —</option>
                {places.map((p) => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </select>
            </label>
          </>
        )}
      </div>
      {error && <p className="hint hint-error">{error}</p>}
      {!error && countries.length === 0 && (
        <p className="hint">База станций пуста: загрузите её командой <code>python -m app.infrastructure.catalog_import places</code>.</p>
      )}
      <p className="hint">Выбор подставляет широту и долготу; их можно поправить вручную.</p>
    </div>
  )
}

/** Выбор геостационарного спутника из каталога; подставляет долготу позиции. */
export function SatellitePicker({
  label,
  onPick,
}: {
  label: string
  onPick: (longitude: string, satellite: SatelliteInfo) => void
}) {
  const [query, setQuery] = useState('')
  const [all, setAll] = useState(false)
  const [chosen, setChosen] = useState('')
  const [satellites, setSatellites] = useState<SatelliteInfo[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetchSatellites(query, all)
      .then((list) => !cancelled && setSatellites(list))
      .catch((e) => !cancelled && setError(message(e)))
    return () => {
      cancelled = true
    }
  }, [query, all])

  const choose = (id: string) => {
    setChosen(id)
    const satellite = satellites.find((s) => String(s.id) === id)
    if (satellite) onPick(formatCoordinate(satellite.longitude_deg, 'lon'), satellite)
  }

  return (
    <div className="picker">
      <div className="picker-row">
        <label className="field">
          <span className="field-label">Поиск по названию</span>
          <input type="text" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="например, Yamal" />
        </label>
        <label className="field">
          <span className="field-label">{label}</span>
          <select value={chosen} onChange={(e) => choose(e.target.value)}>
            <option value="">— выбрать из списка ({satellites.length}) —</option>
            {satellites.map((s) => (
              <option key={s.id} value={s.id}>{formatSlot(s.longitude_deg)} — {s.name}{s.profile ? ' ●' : ''}</option>
            ))}
          </select>
        </label>
        <label className="check">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          <span>включая дрейфующие и с наклонной орбитой</span>
        </label>
      </div>
      {error && <p className="hint hint-error">{error}</p>}
      {satellites.some((s) => s.profile) && <p className="hint">● — для спутника в базе сохранены параметры транспондера: они подставятся при выборе.</p>}
      {!error && satellites.length === 0 && query === '' && (
        <p className="hint">Каталог пуст: загрузите его командой <code>python -m app.infrastructure.catalog_import satellites</code>.</p>
      )}
    </div>
  )
}
