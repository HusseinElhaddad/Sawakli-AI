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

  return <section className="card campaign-chart-card" aria-labelledby="history-title">
    <div className="campaign-section-header"><div><h2 id="history-title">Performance history</h2><p>Explore daily results for this campaign.</p></div>
    <div className="campaign-metric-control"><label htmlFor="history-metric">Metric</label>
    <select id="history-metric" value={metric} onChange={(event) => setMetric(event.target.value as Metric)}>
      {(Object.keys(labels) as Metric[]).map((key) => <option key={key} value={key}>{labels[key]}</option>)}
    </select></div></div>
    <p className="campaign-chart-range">{formatDate(rows[0].date)} – {formatDate(rows[rows.length - 1].date)}</p>
    {valid.length > 0 && <div className="chart-reading"><span>Latest recorded {labels[metric].toLowerCase()}</span><strong>{display(metric, valid[valid.length - 1][metric])}</strong><small>{formatDate(valid[valid.length - 1].date)}</small></div>}
    {valid.length === 0 ? <p>No {labels[metric]} values are available for this period.</p> :
      <TimeSeriesChart metricLabel={labels[metric]} series={[{ name: labels[metric], color: 'var(--color-accent)', points: rows.map((row) => ({ date: row.date, value: row[metric] })) }]} formatValue={(value) => display(metric, value)} />}
    <details className="campaign-values"><summary>View daily values</summary><div style={{ overflowX: 'auto' }}><table><thead><tr><th scope="col">Date</th><th scope="col">{labels[metric]}</th></tr></thead><tbody>
      {rows.map((row) => <tr key={row.date}><td>{formatDate(row.date)}</td><td>{display(metric, row[metric])}</td></tr>)}
    </tbody></table></div></details>
  </section>
}
