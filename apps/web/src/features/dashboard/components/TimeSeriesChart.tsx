'use client'

import { useEffect, useId, useRef, useState } from 'react'
import { addDays } from '../aggregate'
import { formatDate } from '../format'

export type TimeSeries = {
  name: string
  color: string
  dashed?: boolean
  connectPoints?: boolean
  points: readonly { date: string; value: number | null }[]
}

/** Displays normalized daily values without defining an API response shape. */
export function TimeSeriesChart({ series, formatValue, metricLabel = 'Value' }: { series: readonly TimeSeries[]; formatValue: (value: number) => string; metricLabel?: string }) {
  const gradientId = useId().replace(/:/g, '')
  const plotRef = useRef<HTMLDivElement>(null)
  const [chartWidth, setChartWidth] = useState(800)
  useEffect(() => {
    const element = plotRef.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => setChartWidth(Math.max(240, entry.contentRect.width)))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const [activeDate, setActiveDate] = useState<string | null>(null)
  const [inspection, setInspection] = useState({ width: 800, visibleLeft: 0, visibleRight: 800, pointerY: 165 })
  const dates = [...new Set(series.flatMap((line) => line.points.map((point) => point.date)))].sort()
  const values = series.flatMap((line) => line.points.flatMap((point) => point.value === null ? [] : [point.value]))
  if (dates.length === 0 || values.length === 0) return null

  const start = Date.parse(`${dates[0]}T00:00:00Z`)
  const end = Date.parse(`${dates[dates.length - 1]}T00:00:00Z`)
  const min = Math.min(0, ...values)
  const max = Math.max(0, ...values)
  const chartMin = min
  const chartMax = min === max ? max + 1 : max
  const axisValue = (value: number) => Math.abs(value) >= 10000 ? new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 }).format(value) : formatValue(value)
  const left = chartWidth < 600 ? 78 : 110
  const right = chartWidth - 30
  const plotWidth = right - left
  const x = (date: string) => end === start ? (left + right) / 2 : left + plotWidth * (Date.parse(`${date}T00:00:00Z`) - start) / (end - start)
  const y = (value: number) => 280 - 230 * (value - chartMin) / (chartMax - chartMin)
  const selected = activeDate && dates.includes(activeDate) ? activeDate : null
  const dayCount = Math.round((end - start) / 86400000)
  const tickCount = Math.min(9, dayCount + 1, Math.max(2, Math.floor(plotWidth / 75) + 1))
  const ticks = Array.from({ length: tickCount }, (_, index) => new Date(start + (tickCount === 1 ? 0 : Math.round(index * dayCount / (tickCount - 1))) * 86400000).toISOString().slice(0, 10))
  const chooseDate = (clientX: number, clientY: number, svg: SVGSVGElement) => {
    const bounds = svg.getBoundingClientRect()
    if (!bounds.width) return
    const viewport = svg.parentElement?.getBoundingClientRect()
    setInspection({ width: bounds.width, visibleLeft: Math.max(0, (viewport?.left ?? bounds.left) - bounds.left), visibleRight: Math.min(bounds.width, (viewport?.right ?? bounds.right) - bounds.left), pointerY: clientY - bounds.top })
    const position = Math.max(left, Math.min(right, (clientX - bounds.left) / bounds.width * chartWidth))
    const time = end === start ? start : start + (position - left) / plotWidth * (end - start)
    setActiveDate(dates.reduce((closest, date) => Math.abs(Date.parse(`${date}T00:00:00Z`) - time) < Math.abs(Date.parse(`${closest}T00:00:00Z`) - time) ? date : closest, dates[0]))
  }

  // Keep the tooltip in a predictable position and flip only at the chart edges.
  const tooltipPosition = () => {
    if (!selected) return { left: 0, top: 0 }
    const scale = inspection.width / chartWidth
    const height = 330 * scale
    const plotLeft = Math.max(0, inspection.visibleLeft)
    const plotRight = Math.max(plotLeft + 1, Math.min(inspection.width, inspection.visibleRight))
    const boxWidth = Math.min(190, Math.max(100, plotRight - plotLeft - 8))
    const boxHeight = 45 + series.length * 20
    const anchorX = x(selected) * scale
    const candidatesAtDate = series.flatMap((line) => line.points.flatMap((point) => point.date === selected && point.value !== null ? [y(point.value) * scale] : []))
    const anchorY = candidatesAtDate.length ? candidatesAtDate.reduce((closest, pointY) => Math.abs(pointY - inspection.pointerY) < Math.abs(closest - inspection.pointerY) ? pointY : closest) : inspection.pointerY
    const clamp = (value: number, low: number, high: number) => Math.max(low, Math.min(value, Math.max(low, high)))
    const gap = 10
    const preferredLeft = anchorX + gap
    const preferredTop = anchorY - boxHeight - gap
    const left = preferredLeft + boxWidth <= plotRight - 4 ? preferredLeft : anchorX - boxWidth - gap
    const top = preferredTop >= 4 ? preferredTop : anchorY + gap
    return { left: clamp(left, plotLeft + 4, plotRight - boxWidth - 4), top: clamp(top, 4, height - boxHeight - 4), width: boxWidth }
  }

  return <div className="series-chart">
    <div className="series-legend" aria-label="Chart legend">{series.map((line) => <span key={line.name}><i aria-hidden="true" style={{ borderColor: line.color, borderTopStyle: line.dashed ? 'dashed' : 'solid' }} />{line.name}</span>)}</div>
    <div className="series-plot" ref={plotRef}>
      {selected ? <div className="series-tooltip" role="tooltip" style={tooltipPosition()}>
        <strong>{formatDate(selected)}</strong>
        {series.map((line) => {
          const point = line.points.find((item) => item.date === selected)
          return <div key={line.name}><span><i style={{ background: line.color }} />{line.name}</span><b>{point?.value == null ? '—' : formatValue(point.value)}</b></div>
        })}
      </div> : null}
      <svg viewBox={`0 0 ${chartWidth} 330`} role="img" tabIndex={0} aria-label={`${series.map((line) => line.name).join(' and ')} over time; use arrow keys to inspect values; exact values are in the table below`}
        onPointerMove={(event) => chooseDate(event.clientX, event.clientY, event.currentTarget)}
        onPointerLeave={() => setActiveDate(null)}
        onFocus={(event) => {
          const bounds = event.currentTarget.getBoundingClientRect()
          const viewport = event.currentTarget.parentElement?.getBoundingClientRect()
          if (bounds.width) setInspection({ width: bounds.width, visibleLeft: Math.max(0, (viewport?.left ?? bounds.left) - bounds.left), visibleRight: Math.min(bounds.width, (viewport?.right ?? bounds.right) - bounds.left), pointerY: bounds.height / 2 })
          setActiveDate((date) => date ?? dates[0])
        }}
        onBlur={() => setActiveDate(null)}
        onKeyDown={(event) => {
          if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
          event.preventDefault()
          const index = selected ? dates.indexOf(selected) : 0
          setActiveDate(dates[Math.max(0, Math.min(dates.length - 1, index + (event.key === 'ArrowRight' ? 1 : -1)))])
        }}>
        <defs><linearGradient id={gradientId} x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="var(--color-accent)" stopOpacity="0.16" /><stop offset="100%" stopColor="var(--color-accent)" stopOpacity="0.01" /></linearGradient></defs>
        <text x={left} y="24" className="series-axis-title">{metricLabel}</text>
        {[0, 1, 2, 3, 4].map((index) => {
          const value = chartMin + (chartMax - chartMin) * index / 4
          return <g key={index}><line x1={left} x2={right} y1={y(value)} y2={y(value)} className="series-grid" /><text x={left - 14} y={y(value)} textAnchor="end" dominantBaseline="middle" className="series-axis-text">{axisValue(value)}</text></g>
        })}
        {ticks.map((date, index) => <text key={date} x={x(date)} y="304" textAnchor={index === 0 ? 'start' : index === ticks.length - 1 ? 'end' : 'middle'} className="series-axis-text">{new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(new Date(`${date}T00:00:00Z`))}</text>)}
        <text x={(left + right) / 2} y="326" textAnchor="middle" className="series-axis-title">Date ({dates[0].slice(0, 4)}{dates[0].slice(0, 4) !== dates[dates.length - 1].slice(0, 4) ? `–${dates[dates.length - 1].slice(0, 4)}` : ''})</text>
        {selected && <line x1={x(selected)} x2={x(selected)} y1="50" y2="280" className="series-crosshair" />}
        {series.map((line) => {
          const segments: string[] = []
          let previous: { date: string; value: number | null } | undefined
          const points = [...line.points].sort((a, b) => a.date.localeCompare(b.date))
          for (const point of points) {
            if (point.value !== null) {
              const coordinate = `${x(point.date)},${y(point.value)}`
              if (previous && previous.value !== null && (line.connectPoints || addDays(previous.date, 1) === point.date)) segments[segments.length - 1] += ` ${coordinate}`
              else segments.push(coordinate)
            }
            previous = point
          }
          return <g key={line.name}>
            {!line.dashed && segments.filter((segment) => segment.includes(' ')).map((segment, index) => { const coordinates = segment.split(' '); const firstX = coordinates[0].split(',')[0]; const lastX = coordinates[coordinates.length - 1].split(',')[0]; return <polygon key={`area-${index}`} points={`${firstX},280 ${segment} ${lastX},280`} fill={`url(#${gradientId})`} /> })}
            {segments.map((points, index) => <polyline key={index} points={points} fill="none" stroke={line.color} strokeWidth="3" strokeDasharray={line.dashed ? '8 5' : undefined} strokeLinecap="round" strokeLinejoin="round" />)}
            {points.map((point, index) => {
              if (point.value === null) return null
              const previous = points[index - 1]
              const next = points[index + 1]
              const isolated = (!previous || previous.value === null || addDays(previous.date, 1) !== point.date) && (!next || next.value === null || addDays(point.date, 1) !== next.date)
              if (points.length > 30 && selected !== point.date && !isolated) return null
              return <circle key={point.date} cx={x(point.date)} cy={y(point.value)} r={selected === point.date ? 5 : 2.5} fill={line.color}><title>{`${line.name}: ${formatDate(point.date)} — ${formatValue(point.value)}`}</title></circle>
            })}
          </g>
        })}
      </svg>
    </div>
    <p className="series-hint">Hover or use the arrow keys to inspect values. Gaps indicate missing data.</p>
  </div>
}
