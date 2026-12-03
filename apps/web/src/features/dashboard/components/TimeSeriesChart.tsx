import { addDays } from '../aggregate'
import { formatDate } from '../format'

export type TimeSeries = {
  name: string
  color: string
  points: readonly { date: string; value: number | null }[]
}

/** Displays already-normalized daily values; it does not define any API response shape. */
export function TimeSeriesChart({ series, formatValue }: { series: readonly TimeSeries[]; formatValue: (value: number) => string }) {
  const dates = [...new Set(series.flatMap((line) => line.points.map((point) => point.date)))].sort()
  const values = series.flatMap((line) => line.points.flatMap((point) => point.value === null ? [] : [point.value]))
  if (dates.length === 0 || values.length === 0) return null

  const start = Date.parse(`${dates[0]}T00:00:00Z`)
  const end = Date.parse(`${dates[dates.length - 1]}T00:00:00Z`)
  const min = Math.min(0, ...values)
  const max = Math.max(0, ...values)
  const x = (date: string) => end === start ? 330 : 90 + 480 * (Date.parse(`${date}T00:00:00Z`) - start) / (end - start)
  const y = (value: number) => max === min ? 180 : 180 - 150 * (value - min) / (max - min)

  return <>
    <div aria-label="Chart legend">{series.map((line) => <span key={line.name} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, marginRight: 16 }}><span aria-hidden="true" style={{ width: 16, height: 3, background: line.color }} />{line.name}</span>)}</div>
    <p className="muted-line">Gaps indicate missing days or unavailable values.</p>
    <svg viewBox="0 0 600 225" role="img" aria-label={`${series.map((line) => line.name).join(' and ')} over time; exact values are in the table below`} style={{ width: '100%', maxHeight: 300 }}>
      {[min, (min + max) / 2, max].map((value, index) => <g key={index}>
        <line x1="90" x2="570" y1={y(value)} y2={y(value)} stroke="currentColor" opacity="0.2" />
        <text x="82" y={y(value)} textAnchor="end" dominantBaseline="middle" fontSize="11" fill="currentColor">{formatValue(value)}</text>
      </g>)}
      <text x="90" y="205" fontSize="11" fill="currentColor">{formatDate(dates[0])}</text>
      {end !== start && <text x="570" y="205" textAnchor="end" fontSize="11" fill="currentColor">{formatDate(dates[dates.length - 1])}</text>}
      {series.map((line) => {
        const segments: string[] = []
        let previous: { date: string; value: number | null } | undefined
        const points = [...line.points].sort((a, b) => a.date.localeCompare(b.date))
        for (const point of points) {
          if (point.value !== null) {
            const coordinate = `${x(point.date)},${y(point.value)}`
            if (previous && previous.value !== null && addDays(previous.date, 1) === point.date) segments[segments.length - 1] += ` ${coordinate}`
            else segments.push(coordinate)
          }
          previous = point
        }
        return <g key={line.name}>
          {segments.map((points, index) => <polyline key={index} points={points} fill="none" stroke={line.color} strokeWidth="3" />)}
          {points.map((point) => point.value === null ? null : <circle key={point.date} cx={x(point.date)} cy={y(point.value)} r="3" fill={line.color}><title>{`${line.name}: ${formatDate(point.date)} — ${formatValue(point.value)}`}</title></circle>)}
        </g>
      })}
    </svg>
  </>
}
