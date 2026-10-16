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
            {response.rows.map((row) => (
              <tr key={row.direction}>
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
        <details key={response.rows[index].direction} className="card link-details">
          <summary>Full budget: {response.rows[index].direction}</summary>
          <BudgetReportView response={link} />
        </details>
      ))}
    </section>
  )
}
