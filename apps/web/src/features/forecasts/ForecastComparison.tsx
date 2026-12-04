'use client'

import { useState } from 'react'
import type { DailyMetric } from '@/types'
import { formatDate, formatMoney, formatRoas } from '@/features/dashboard/format'
import { TimeSeriesChart } from '@/features/dashboard/components/TimeSeriesChart'
import { decimalValue, type ForecastRow } from './api'

type Metric = 'spend' | 'conversions' | 'roas'
const labels: Record<Metric, string> = { spend: 'Spend', conversions: 'Conversions', roas: 'ROAS' }

export function ForecastComparison({ history, forecasts }: { history: readonly DailyMetric[]; forecasts: readonly ForecastRow[] }) {
  const [metric, setMetric] = useState<Metric>('spend')
  const predicted = forecasts.filter((row) => row.metric_name === metric).sort((a, b) => a.forecast_date.localeCompare(b.forecast_date))
  const firstForecast = predicted[0]?.forecast_date
  const lastForecast = predicted[predicted.length - 1]?.forecast_date
  const actualRows = firstForecast && lastForecast
    ? [...history.filter((row) => row.date < firstForecast).slice(-30), ...history.filter((row) => row.date >= firstForecast && row.date <= lastForecast)]
    : []
  const actual = actualRows.map((row) => ({ date: row.date, value: row[metric] }))
  const hasActual = actual.some((point) => point.value !== null)
  const format = (value: number) => metric === 'roas' ? formatRoas(value) : metric === 'conversions' ? new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(value) : formatMoney(value)
  let points: { date: string; value: number }[]
  try { points = predicted.map((row) => ({ date: row.forecast_date, value: decimalValue(row.value) })) }
  catch { return <div className="data-state data-state-error" role="alert">Forecast values could not be displayed.</div> }
  const dates = [...new Set([...actual.map((point) => point.date), ...points.map((point) => point.date)])].sort()
  const actualByDate = new Map(actual.map((point) => [point.date, point.value]))
  const forecastByDate = new Map(points.map((point) => [point.date, point.value]))

  return <section className="card campaign-chart-card" aria-labelledby="forecast-title">
    <div className="campaign-section-header"><div><h2 id="forecast-title">Actual vs forecast</h2><p>Compare recorded results with estimated performance.</p></div>
    <div className="campaign-metric-control"><label htmlFor="forecast-metric">Forecast metric</label>
    <select id="forecast-metric" value={metric} onChange={(event) => setMetric(event.target.value as Metric)}>
      {(Object.keys(labels) as Metric[]).map((name) => <option key={name} value={name}>{labels[name]}</option>)}
    </select></div></div>
    <p className="campaign-chart-range">Actual values are recorded results. Forecast points are estimates for the dates shown; the dashed line connects those points and does not predict the days between them.</p>
    {points.length === 0 ? <p>No {labels[metric]} forecast is available for this campaign.</p> : <>
      {!hasActual && <p>No recorded actual values are available for this forecast period.</p>}
      <TimeSeriesChart metricLabel={labels[metric]} series={[...(hasActual ? [{ name: 'Actual', color: 'var(--color-accent)', points: actual }] : []), { name: 'Forecast', color: 'var(--color-warning)', dashed: true, connectPoints: true, points }]} formatValue={format} />
      <div className="forecast-points" aria-label={`${labels[metric]} forecast estimates`}>
        {points.map((point) => <div className="forecast-point" key={point.date}><span>{formatDate(point.date)}</span><strong>{format(point.value)}</strong><small>Estimated {labels[metric].toLowerCase()}</small></div>)}
      </div>
      <details className="campaign-values"><summary>View actual and forecast values</summary><div style={{ overflowX: 'auto' }}><table><thead><tr><th scope="col">Date</th><th scope="col">Actual {labels[metric]}</th><th scope="col">Forecast {labels[metric]}</th></tr></thead><tbody>{dates.map((date) => {
        const actualValue = actualByDate.get(date)
        const forecastValue = forecastByDate.get(date)
        return <tr key={date}><td>{formatDate(date)}</td><td>{actualValue == null ? '—' : format(actualValue)}</td><td>{forecastValue == null ? '—' : format(forecastValue)}</td></tr>
      })}</tbody></table></div></details>
    </>}
  </section>
}
