import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { TimeSeriesChart } from '@/features/dashboard/components/TimeSeriesChart'

describe('TimeSeriesChart', () => {
  it('labels axes and separates missing days and null values for independent series', () => {
    const { container } = render(<TimeSeriesChart formatValue={(value) => value.toFixed(1)} series={[
      { name: 'Actual', color: 'red', points: [{ date: '2026-01-01', value: 1 }, { date: '2026-01-02', value: 2 }, { date: '2026-01-04', value: 3 }] },
      { name: 'Example', color: 'blue', points: [{ date: '2026-01-02', value: null }, { date: '2026-01-03', value: 4 }] },
    ]} />)
    expect(screen.getByRole('img', { name: /Actual and Example/ })).toBeInTheDocument()
    expect(screen.getByText('1 Jan 2026')).toBeInTheDocument()
    expect(screen.getByText('4 Jan 2026')).toBeInTheDocument()
    expect(screen.getByText('4.0')).toBeInTheDocument()
    expect(container.querySelectorAll('polyline')).toHaveLength(3)
    expect(container.querySelectorAll('circle')).toHaveLength(4)
    expect(screen.getByText('Actual: 2 Jan 2026 — 2.0')).toBeInTheDocument()
  })
})
