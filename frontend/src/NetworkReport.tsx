import { BudgetReportView } from './BudgetReportView'
import type { NetworkResponse, TransponderTotals } from './networkTypes'

const num = (value: number, digits = 2) => value.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })

const OPERATING_POINT: Record<TransponderTotals['operating_point'], string> = {
  balanced: 'balanced: the carriers take all the output power of the transponder at this back-off',
  spare_power: 'the carriers need less power than the transponder has at this back-off (light load)',
  power_limited: 'power limited: the carriers need more power than the transponder has at the highest drive',
  given: 'back-off given by the user',
}

/** The result of the network calculation: the table of the directions (all in English, as the SatMaster report), the totals, the notes. */
export function NetworkReport({ response }: { response: NetworkResponse }) {
  const t = response.transponder
  return (
    <section className="network-report" aria-label="Network report">
      <section className="card verdict-card">
        <h3>{response.network_works ? 'The network works' : 'The network does not work'}</h3>
        <p className="verdict-margin">
          {t.free_bandwidth_mhz < t.bandwidth_mhz ? `Free band ${num(t.free_bandwidth_mhz, 1)} MHz of the transponder ${num(t.bandwidth_mhz, 1)} MHz` : `Transponder ${num(t.bandwidth_mhz, 1)} MHz`},{' '}
          {t.carriers} carrier{t.carriers === 1 ? '' : 's'}: bandwidth {num(t.used_bandwidth_pct, 1)} %, power (PEB) {num(t.used_peb_pct, 1)} % — limited by: {t.limited_by}.
        </p>
      </section>

      <section className="card">
        <h3>Directions</h3>
        <table className="report-table network-table">
          <thead>
            <tr>
              <th>Direction</th>
              <th>Antenna Tx → Rx, m</th>
              <th className="num">Overall availability, %</th>
              <th className="num">HPA power (BUC), W</th>
              <th className="num">SFD, dBW/m²</th>
              <th className="num">BW, MHz</th>
              <th className="num">PEB, MHz</th>
              <th className="num">Info rate, Mbit/s</th>
              <th>Standard</th>
              <th>ModCod</th>
              <th className="num">Roll-off</th>
              <th className="num">Link efficiency, bit/s/Hz</th>
              <th className="num">Margin, dB</th>
            </tr>
          </thead>
          <tbody>
            {response.rows.map((row, index) => (
              <tr key={`${row.direction}-${index}`}>
                <td>{row.direction}</td>
                <td>{row.antennas_m}</td>
                <td className="num">{num(row.overall_availability_pct, 4)}</td>
                <td className="num">
                  {num(row.hpa_power_w)}
                  {row.hpa_limit_w !== null && <span className="hint"> / limit {num(row.hpa_limit_w, 0)}</span>}
                </td>
                <td className="num">{num(row.effective_sfd_dbw_m2)}</td>
                <td className="num">{num(row.allocated_bandwidth_mhz)}</td>
                <td className="num">{num(row.peb_mhz)}</td>
                <td className="num">{num(row.information_rate_mbps, 3)}</td>
                <td>{row.standard}</td>
                <td>{row.modcod}</td>
                <td className="num">{num(row.roll_off)}</td>
                <td className="num">{num(row.link_efficiency_bps_hz, 3)}</td>
                <td className={row.margin_db >= -0.005 && row.link_works ? 'num cell-ok' : 'num cell-bad'}>{num(row.margin_db)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th>{t.free_bandwidth_mhz < t.bandwidth_mhz ? `Free band total (${num(t.free_bandwidth_mhz, 1)} MHz)` : 'Transponder total'}</th>
              <td />
              <td />
              <td />
              <td />
              <td className="num">
                {num(t.used_bandwidth_mhz)} ({num(t.used_bandwidth_pct, 1)} %)
              </td>
              <td className="num">
                {num(t.used_peb_mhz)} ({num(t.used_peb_pct, 1)} %)
              </td>
              <td className="num">{num(response.rows.reduce((sum, r) => sum + r.information_rate_mbps, 0), 3)}</td>
              <td colSpan={5}>Limited by: {t.limited_by}</td>
            </tr>
          </tfoot>
        </table>
      </section>

      {response.cnc && (
        <section className="card">
          <h3>Carrier-in-carrier (CnC)</h3>
          <p className="verdict-margin">
            Both carriers share ONE frequency: {num(response.cnc.cnc_bandwidth_mhz)} MHz of transponder band against {num(response.cnc.duplex_bandwidth_mhz)} MHz of the same pair as a plain duplex — saving{' '}
            {num(response.cnc.bandwidth_saving_mhz)} MHz ({num(response.cnc.bandwidth_saving_pct, 1)} %). The price is the CDM-760 degradation added to the required Es/N0 of each carrier.
          </p>
          <table className="report-table">
            <thead>
              <tr>
                <th>Direction</th>
                <th className="num">Level ratio r, dB</th>
                <th className="num">Degradation Δ(r), dB</th>
                <th className="num">Margin with CnC, dB</th>
                <th className="num">Margin without CnC (same HPA), dB</th>
              </tr>
            </thead>
            <tbody>
              {response.cnc.directions.map((d) => (
                <tr key={d.direction}>
                  <td>{d.direction}</td>
                  <td className="num">{num(d.level_ratio_db)}</td>
                  <td className="num">{num(d.degradation_db, 3)}</td>
                  <td className={d.margin_db >= -0.005 ? 'num cell-ok' : 'num cell-bad'}>{num(d.margin_db)}</td>
                  <td className={d.margin_plain_db >= -0.005 ? 'num cell-ok' : 'num cell-bad'}>{num(d.margin_plain_db)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {response.mesh && (
        <section className="card">
          <h3>Mesh</h3>
          <p className="verdict-margin">
            {response.mesh.mode === 'via_hub'
              ? 'Via HUB: two independent hops per pair (margin = worst hop, availability = product, delay = sum of four earth–satellite paths, rate = smaller hop).'
              : 'One hop: direct pair budgets in the shared transponder.'}{' '}
            Worst pair: <strong>{response.mesh.worst_pair}</strong>; simultaneous carriers K = {response.mesh.simultaneous_carriers}.
          </p>
          <table className="report-table">
            <thead>
              <tr>
                <th>Pair</th>
                <th>Hops</th>
                <th className="num">Margin, dB</th>
                <th className="num">Availability, %</th>
                <th className="num">Delay, ms</th>
                <th className="num">Info rate, Mbit/s</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {response.mesh.pairs.map((pair) => (
                <tr key={pair.direction}>
                  <td>{pair.direction}</td>
                  <td>{pair.hops.join(', ')}</td>
                  <td className={pair.margin_db >= -0.005 && pair.link_works ? 'num cell-ok' : 'num cell-bad'}>{num(pair.margin_db)}</td>
                  <td className="num">{num(pair.availability_pct, 4)}</td>
                  <td className="num">{num(pair.delay_ms, 1)}</td>
                  <td className="num">{num(pair.information_rate_mbps, 3)}</td>
                  <td>{pair.link_works ? 'Works' : 'Does not work'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {response.mesh.mode === 'one_hop' && (
            <>
              <h4>Margin matrix, dB</h4>
              {(() => {
                const nodes = Array.from(new Set(response.mesh?.pairs.flatMap((p) => [p.source, p.destination]) ?? []))
                return (
                  <table className="report-table">
                    <thead>
                      <tr>
                        <th>Tx \ Rx</th>
                        {nodes.map((name) => (
                          <th key={name} className="num">{name}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {nodes.map((source) => (
                        <tr key={source}>
                          <th>{source}</th>
                          {nodes.map((destination) => {
                            const pair = response.mesh?.pairs.find((p) => p.source === source && p.destination === destination)
                            return (
                              <td key={destination} className="num">
                                {pair ? num(pair.margin_db) : '—'}
                              </td>
                            )
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )
              })()}
            </>
          )}
        </section>
      )}

      {response.acm && (
        <section className="card">
          <h3>ACM outbound</h3>
          <p className="verdict-margin">
            One shared carrier at {num(response.acm.symbol_rate_msps, 3)} Msym/s; guaranteed mean throughput {num(response.acm.throughput_mbps, 3)}{' '}
            Mbit/s (the sum of the guaranteed spectral efficiencies of the remotes).
          </p>
          <table className="report-table">
            <thead>
              <tr>
                <th>Remote</th>
                <th>Peak ModCod (clear sky)</th>
                <th>Guaranteed ModCod (worst rain)</th>
                <th className="num">Peak efficiency, bit/s/Hz</th>
                <th className="num">Guaranteed efficiency, bit/s/Hz</th>
                <th className="num">Clear Es/(N0+I0), dB</th>
                <th className="num">Worst rain Es/(N0+I0), dB</th>
              </tr>
            </thead>
            <tbody>
              {response.acm.rows.map((row) => (
                <tr key={row.station}>
                  <td>{row.station}</td>
                  <td>{row.peak_modcod}</td>
                  <td>{row.guaranteed_modcod}</td>
                  <td className="num">{num(row.peak_efficiency_bps_hz, 3)}</td>
                  <td className="num">{num(row.guaranteed_efficiency_bps_hz, 3)}</td>
                  <td className="num">{num(row.clear_cni_db)}</td>
                  <td className="num">{num(row.availability_cni_db)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section className="card">
        <h3>BUC power</h3>
        <p className="verdict-margin">
          The largest BUC in the network: {num(response.buc.max_power_w, 1)} W ({response.buc.max_station}).
        </p>
        <table className="report-table">
          <thead>
            <tr>
              <th>Station</th>
              <th className="num">Antenna, m</th>
              <th className="num">Carriers sent</th>
              <th className="num">BUC power needed, W</th>
              <th className="num">BUC limit, W</th>
              <th className="num">Share of the limit, %</th>
            </tr>
          </thead>
          <tbody>
            {response.buc.stations.map((b) => (
              <tr key={b.station}>
                <td>{b.station}</td>
                <td className="num">{b.antenna_diameter_m}</td>
                <td className="num">{b.carriers}</td>
                <td className="num">{num(b.power_w, 1)}</td>
                <td className="num">{b.limit_w === null ? '—' : num(b.limit_w, 0)}</td>
                <td className="num">{b.share_of_limit_pct === null ? '—' : num(b.share_of_limit_pct, 1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="card">
        <h3>Transponder operating point</h3>
        <table className="report-table">
          <tbody>
            <tr><td>Output back-off total, dB</td><td className="num">{num(t.obo_db)}</td></tr>
            <tr><td>Input back-off total, dB</td><td className="num">{num(t.ibo_db)}</td></tr>
            <tr><td>Transponder C/IM, dB</td><td className="num">{t.c_over_im_db === null ? '—' : num(t.c_over_im_db)}</td></tr>
            <tr><td>Operating point</td><td>{OPERATING_POINT[t.operating_point]}</td></tr>
          </tbody>
        </table>
      </section>

      {response.notes.length > 0 && (
        <section className="card">
          <h3>What the program decided</h3>
          <ul className="notes">
            {response.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </section>
      )}

      {response.validity.length > 0 && (
        <section className="card validity" aria-label="Limits of the result">
          <h3>Limits of the result</h3>
          <ul>
            {response.validity.map((note) => (
              <li key={note.code} className={`validity-${note.severity}`}>
                <strong>{note.severity === 'warning' ? 'Warning: ' : 'Note: '}</strong>
                {note.message}
              </li>
            ))}
          </ul>
        </section>
      )}

      {response.links.map((link, index) => (
        <details key={`${response.rows[index].direction}-${index}`} className="card link-details">
          <summary>Full budget: {response.rows[index].direction}</summary>
          <BudgetReportView response={link} />
        </details>
      ))}
    </section>
  )
}
