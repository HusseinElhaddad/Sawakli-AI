'use client'

import { useState } from 'react'
import type { DailyMetric } from '@/types'
import { formatDate, formatInteger, formatMoney, formatPercent, formatRoas } from '../format'
import { TimeSeriesChart } from './TimeSeriesChart'

type Metric = 'spend' | 'revenue' | 'clicks' | 'impressions' | 'conversions' | 'ctr' | 'cpc' | 'cpa' | 'roas'
const labels: Record<Metric, string> = { spend: 'Spend', revenue: 'Revenue', clicks: 'Clicks', impressions: 'Impressions', conversions: 'Conversions', ctr: 'CTR', cpc: 'CPC', cpa: 'CPA', roas: 'ROAS' }

function display(metric: Metric, value: number | null): string {
  if (metric === 'ctr') return formatPercent(value)
  if (metric === 'roas') return formatRoas(value)
  if (metric === 'clicks' || metric === 'impressions' || metric === 'conversions') return value === null ? '—' : formatInteger(value)
  return formatMoney(value)
}

export function HistoryChart({ rows }: { rows: readonly DailyMetric[] }) {
  const [metric, setMetric] = useState<Metric>('spend')
  const valid = rows.filter((row) => row[metric] !== null)

  return <section className="card" aria-labelledby="history-title">
    <div className="card-header"><h2 id="history-title">Performance history</h2></div>
    <label htmlFor="history-metric">Metric </label>
    <select id="history-metric" value={metric} onChange={(event) => setMetric(event.target.value as Metric)}>
      {(Object.keys(labels) as Metric[]).map((key) => <option key={key} value={key}>{labels[key]}</option>)}
    </select>
    <p className="muted-line">{formatDate(rows[0].date)} – {formatDate(rows[rows.length - 1].date)}. Gaps indicate missing days or unavailable values.</p>
    {valid.length === 0 ? <p>No {labels[metric]} values are available for this period.</p> :
      <TimeSeriesChart series={[{ name: labels[metric], color: 'currentColor', points: rows.map((row) => ({ date: row.date, value: row[metric] })) }]} formatValue={(value) => display(metric, value)} />}
    <details><summary>View daily values</summary><div style={{ overflowX: 'auto' }}><table><thead><tr><th scope="col">Date</th><th scope="col">{labels[metric]}</th></tr></thead><tbody>
      {rows.map((row) => <tr key={row.date}><td>{formatDate(row.date)}</td><td>{display(metric, row[metric])}</td></tr>)}
    </tbody></table></div></details>
  </section>
}
