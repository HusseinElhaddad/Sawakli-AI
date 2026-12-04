import { act, fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { TimeSeriesChart } from '@/features/dashboard/components/TimeSeriesChart'

describe('TimeSeriesChart', () => {
  it('adapts date labels and chart width to the available space', () => {
    let resize: ResizeObserverCallback | undefined
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { resize = callback }
      observe() {} disconnect() {}
    })
    const { container, unmount } = render(<TimeSeriesChart formatValue={String} series={[{ name: 'Spend', color: 'blue', points: [{ date: '2026-01-01', value: 5 }, { date: '2026-01-31', value: 8 }] }]} />)
    expect(container.querySelectorAll('.series-axis-text')).toHaveLength(14)
    act(() => resize?.([{ contentRect: { width: 350 } } as ResizeObserverEntry], {} as ResizeObserver))
    expect(screen.getByRole('img')).toHaveAttribute('viewBox', '0 0 350 330')
    expect(container.querySelectorAll('.series-axis-text')).toHaveLength(9)
    unmount()
    vi.unstubAllGlobals()
  })
  it('connects sparse forecast points only when explicitly requested', () => {
    const { container } = render(<TimeSeriesChart formatValue={String} series={[{ name: 'Forecast', color: 'blue', dashed: true, connectPoints: true, points: [{ date: '2026-01-08', value: 5 }, { date: '2026-01-15', value: 8 }] }]} />)
    expect(container.querySelector('polyline')?.getAttribute('points')?.split(' ')).toHaveLength(2)
  })
  it('labels axes and separates missing days and null values for independent series', () => {
    const { container } = render(<TimeSeriesChart formatValue={(value) => value.toFixed(1)} series={[
      { name: 'Actual', color: 'red', points: [{ date: '2026-01-01', value: 1 }, { date: '2026-01-02', value: 2 }, { date: '2026-01-04', value: 3 }] },
      { name: 'Example', color: 'blue', points: [{ date: '2026-01-02', value: null }, { date: '2026-01-03', value: 4 }] },
    ]} />)
    expect(screen.getByRole('img', { name: /Actual and Example/ })).toBeInTheDocument()
    expect(screen.getByText('1 Jan')).toBeInTheDocument()
    expect(screen.getByText('4 Jan')).toBeInTheDocument()
    expect(screen.getByText('4.0')).toBeInTheDocument()
    expect(container.querySelectorAll('polyline')).toHaveLength(3)
    expect(container.querySelectorAll('circle')).toHaveLength(4)
    expect(screen.getByText('Actual: 2 Jan 2026 — 2.0')).toBeInTheDocument()
  })

  it('shows date and series values when using the keyboard, including missing values', () => {
    render(<TimeSeriesChart metricLabel="Spend" formatValue={(value) => value.toFixed(2)} series={[
      { name: 'Actual', color: 'red', points: [{ date: '2026-01-01', value: 5 }, { date: '2026-01-02', value: 8 }] },
      { name: 'Forecast', color: 'blue', points: [{ date: '2026-01-02', value: 9 }] },
    ]} />)
    expect(screen.getByText('Spend')).toBeInTheDocument()
    expect(screen.getByText('Date (2026)')).toBeInTheDocument()
    const chart = screen.getByRole('img')
    fireEvent.focus(chart)
    expect(screen.getByRole('tooltip')).toHaveTextContent('5.00')
    expect(screen.getByRole('tooltip')).toHaveTextContent('—')
    fireEvent.keyDown(chart, { key: 'ArrowRight' })
    expect(screen.getByRole('tooltip')).toHaveTextContent('2 Jan 2026')
    expect(screen.getByRole('tooltip')).toHaveTextContent('8.00')
    expect(screen.getByRole('tooltip')).toHaveTextContent('9.00')
    fireEvent.blur(chart)
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument()
  })

  it('selects the nearest date on pointer movement', () => {
    render(<TimeSeriesChart formatValue={String} series={[{ name: 'Spend', color: 'blue', points: [{ date: '2026-01-01', value: 5 }, { date: '2026-01-02', value: 8 }] }]} />)
    const chart = screen.getByRole('img')
    chart.getBoundingClientRect = () => ({ left: 0, width: 800, top: 0, right: 800, bottom: 330, height: 330, x: 0, y: 0, toJSON: () => ({}) })
    fireEvent(chart, new MouseEvent('pointermove', { bubbles: true, clientX: 760 }))
    expect(screen.getByRole('tooltip')).toHaveTextContent('2 Jan 2026')
    fireEvent.pointerLeave(chart)
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument()
  })

  it('distributes date labels over the calendar range even when observations are sparse', () => {
    const { container } = render(<TimeSeriesChart formatValue={String} series={[{ name: 'Spend', color: 'blue', points: [{ date: '2026-01-01', value: 5 }, { date: '2026-01-31', value: 8 }] }]} />)
    const dateLabels = Array.from(container.querySelectorAll('.series-axis-text')).map((label) => label.textContent).filter((text) => text?.includes('Jan'))
    expect(dateLabels).toEqual(['1 Jan', '5 Jan', '9 Jan', '12 Jan', '16 Jan', '20 Jan', '24 Jan', '27 Jan', '31 Jan'])
    fireEvent.focus(screen.getByRole('img'))
    expect(screen.getByRole('tooltip').closest('.series-plot')).toBeInTheDocument()
  })

  it('keeps zero-only data on a nonnegative scale', () => {
    render(<TimeSeriesChart formatValue={String} series={[{ name: 'Spend', color: 'blue', points: [{ date: '2026-01-01', value: 0 }] }]} />)
    expect(screen.queryByText('-1')).not.toBeInTheDocument()
    expect(screen.getByText('0')).toBeInTheDocument()
  })

  it('moves the tooltip vertically with the inspected point and keeps it inside the visible chart', () => {
    render(<TimeSeriesChart formatValue={String} series={[{ name: 'Spend', color: 'blue', points: [{ date: '2026-01-01', value: 1 }, { date: '2026-01-02', value: 9 }] }]} />)
    const chart = screen.getByRole('img')
    const bounds = { left: 0, width: 800, top: 0, right: 800, bottom: 330, height: 330, x: 0, y: 0, toJSON: () => ({}) }
    chart.getBoundingClientRect = () => bounds
    if (chart.parentElement) chart.parentElement.getBoundingClientRect = () => bounds
    fireEvent(chart, new MouseEvent('pointermove', { bubbles: true, clientX: 110, clientY: 255 }))
    const firstTop = Number.parseFloat(screen.getByRole('tooltip').style.top)
    fireEvent(chart, new MouseEvent('pointermove', { bubbles: true, clientX: 770, clientY: 50 }))
    const tooltip = screen.getByRole('tooltip')
    expect(Number.parseFloat(tooltip.style.top)).not.toBe(firstTop)
    expect(Number.parseFloat(tooltip.style.top)).toBeGreaterThanOrEqual(0)
    expect(Number.parseFloat(tooltip.style.left)).toBeLessThanOrEqual(610)
  })

  it('keeps the tooltip above and to the right while there is room', () => {
    render(<TimeSeriesChart formatValue={String} series={[{ name: 'Spend', color: 'blue', points: [
      { date: '2026-01-01', value: 10 }, { date: '2026-01-02', value: 5 },
      { date: '2026-01-03', value: 5 }, { date: '2026-01-04', value: 10 },
    ] }]} />)
    const chart = screen.getByRole('img')
    const bounds = { left: 0, width: 800, top: 0, right: 800, bottom: 330, height: 330, x: 0, y: 0, toJSON: () => ({}) }
    chart.getBoundingClientRect = () => bounds
    if (chart.parentElement) chart.parentElement.getBoundingClientRect = () => bounds
    fireEvent(chart, new MouseEvent('pointermove', { bubbles: true, clientX: 330, clientY: 165 }))
    const tooltip = screen.getByRole('tooltip')
    expect(Number.parseFloat(tooltip.style.left)).toBe(340)
    expect(Number.parseFloat(tooltip.style.top)).toBeLessThan(165)
    fireEvent(chart, new MouseEvent('pointermove', { bubbles: true, clientX: 550, clientY: 165 }))
    expect(Number.parseFloat(tooltip.style.left)).toBe(560)
    expect(Number.parseFloat(tooltip.style.top)).toBeLessThan(165)
  })
})
