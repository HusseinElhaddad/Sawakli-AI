import { fireEvent, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClientProvider } from '@tanstack/react-query'
import { CampaignInsights } from '@/features/forecasts/CampaignInsights'
import { ForecastComparison } from '@/features/forecasts/ForecastComparison'
import { getCampaignAnomalies, getForecasts } from '@/features/forecasts/api'
import { renderWithClient } from './helpers/render'

vi.mock('@/features/forecasts/api', async (original) => ({ ...(await original<typeof import('@/features/forecasts/api')>()), getForecasts: vi.fn(), getCampaignAnomalies: vi.fn() }))
const base = { state: 'ready' as const, refreshing: false, run: null, warnings: [], omissions: [], error_code: null }
const history = [{ date: '2026-01-01', spend: 10, revenue: 20, clicks: 4, impressions: 100, conversions: 2, ctr: 0.04, cpc: 2.5, cpa: 5, roas: 2 }]

describe('campaign AI outputs', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(getCampaignAnomalies).mockResolvedValue({ ...base, data: [] })
    vi.mocked(getForecasts).mockResolvedValue({ ...base, campaigns_without_forecast: [], data: [{ id: 'f1', campaign_id: 'c1', metric_name: 'spend', forecast_date: '2026-01-02', value: '12.50', ci_lower: null, ci_upper: null, model_used: null, created_at: '2026-01-01T00:00:00Z' }] })
  })
  it('renders actual and forecast series using the signed-in token', async () => {
    renderWithClient(<CampaignInsights orgId="org-1" token="test-token" campaignId="c1" history={history} />)
    expect(await screen.findByRole('img', { name: /Actual and Forecast/ })).toBeInTheDocument()
    expect(screen.getAllByText('12.50').length).toBeGreaterThan(0)
    expect(getForecasts).toHaveBeenCalledWith('test-token', 'c1')
    fireEvent.change(screen.getByLabelText('Forecast metric'), { target: { value: 'roas' } })
    expect(screen.getByText('No ROAS forecast is available for this campaign.')).toBeInTheDocument()
  })
  it('distinguishes processing from no data', async () => {
    vi.mocked(getForecasts).mockResolvedValue({ ...base, state: 'processing', data: [], campaigns_without_forecast: [] })
    renderWithClient(<CampaignInsights orgId="org-1" token="test-token" campaignId="c1" history={history} />)
    expect(await screen.findByText(/Analysis is processing. Forecasts/)).toBeInTheDocument()
    expect(screen.queryByText('No forecast is available for this campaign.')).not.toBeInTheDocument()
  })
  it.each([
    ['no_data' as const, /No forecast is available yet/],
    ['failed' as const, /Analysis failed/],
  ])('shows the API %s state without a forecast chart', async (state, message) => {
    vi.mocked(getForecasts).mockResolvedValue({ ...base, state, data: [], campaigns_without_forecast: [] })
    renderWithClient(<CampaignInsights orgId="org-1" token="test-token" campaignId="c1" history={history} />)
    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: /Actual and Forecast/ })).not.toBeInTheDocument()
  })
  it('keeps completed results visible while a newer run refreshes', async () => {
    vi.mocked(getForecasts).mockResolvedValue({ ...base, refreshing: true, campaigns_without_forecast: [], data: [{ id: 'f1', campaign_id: 'c1', metric_name: 'spend', forecast_date: '2026-01-02', value: '12.50', ci_lower: null, ci_upper: null, model_used: null, created_at: '2026-01-01T00:00:00Z' }] })
    renderWithClient(<CampaignInsights orgId="org-1" token="test-token" campaignId="c1" history={history} />)
    expect(await screen.findByRole('img', { name: /Actual and Forecast/ })).toBeInTheDocument()
    expect(screen.getByText(/Analysis is updating/)).toBeInTheDocument()
  })
  it('requests the next anomaly page with the same organization session', async () => {
    const rows = Array.from({ length: 50 }, (_, index) => ({ id: `a${index}`, campaign_id: 'c1', metric_name: 'cpa', detected_at: '2026-01-01T00:00:00Z', anomaly_score: '3.2', severity: 'high' as const, direction: 'above' as const, created_at: '2026-01-01T00:00:00Z' }))
    vi.mocked(getCampaignAnomalies).mockImplementation(async (_token, _campaign, offset) => ({ ...base, data: offset === 0 ? rows : [] }))
    renderWithClient(<CampaignInsights orgId="org-1" token="test-token" campaignId="c1" history={history} />)
    fireEvent.click(await screen.findByRole('button', { name: 'Next' }))
    expect(await screen.findByText('No anomalies were found for this campaign.')).toBeInTheDocument()
    expect(getCampaignAnomalies).toHaveBeenLastCalledWith('test-token', 'c1', 50)
  })
  it('renders campaign-specific anomaly context', async () => {
    vi.mocked(getCampaignAnomalies).mockResolvedValue({ ...base, data: [{ id: 'a1', campaign_id: 'c1', metric_name: 'cpa', detected_at: '2026-01-01T00:00:00Z', anomaly_score: '3.2', severity: 'high', direction: 'above', created_at: '2026-01-01T00:00:00Z' }] })
    renderWithClient(<CampaignInsights orgId="org-1" token="test-token" campaignId="c1" history={history} />)
    expect(await screen.findByText(/cpa was above/)).toHaveTextContent('Severity: high')
  })
  it('compares actuals from the forecast period even if more recent data exists', () => {
    const rows = [history[0], { ...history[0], date: '2026-01-02', spend: 11 }, { ...history[0], date: '2026-02-10', spend: 99 }]
    const forecasts = [{ id: 'f1', campaign_id: 'c1', metric_name: 'spend', forecast_date: '2026-01-02', value: '12.50', ci_lower: null, ci_upper: null, model_used: null, created_at: '2026-01-01T00:00:00Z' }]
    renderWithClient(<ForecastComparison history={rows} forecasts={forecasts} />)
    expect(screen.getByText('Actual: 2 Jan 2026 — 11.00')).toBeInTheDocument()
    expect(screen.queryByText('Actual: 10 Feb 2026 — 99.00')).not.toBeInTheDocument()
    const table = screen.getByRole('table', { hidden: true })
    expect(within(table).getByText('11.00')).toBeInTheDocument()
    expect(within(table).getByText('12.50')).toBeInTheDocument()
    expect(within(table).getAllByText('—')).toHaveLength(1)
  })
  it('handles unavailable history independently from anomaly results', async () => {
    renderWithClient(<CampaignInsights orgId="org-1" token="test-token" campaignId="c1" history={null} />)
    expect(await screen.findByText(/Campaign history must load/)).toBeInTheDocument()
    expect(await screen.findByText('No anomalies were found for this campaign.')).toBeInTheDocument()
  })
  it('clearly labels a forecast with no recorded actual values', () => {
    const forecasts = [{ id: 'f1', campaign_id: 'c1', metric_name: 'spend', forecast_date: '2026-01-02', value: '12.50', ci_lower: null, ci_upper: null, model_used: null, created_at: '2026-01-01T00:00:00Z' }]
    renderWithClient(<ForecastComparison history={[]} forecasts={forecasts} />)
    expect(screen.getByText('No recorded actual values are available for this forecast period.')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /Forecast over time/ })).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: /Actual and Forecast/ })).not.toBeInTheDocument()
  })
  it('requests new forecasts after switching organizations', async () => {
    const view = renderWithClient(<CampaignInsights orgId="org-1" token="token-1" campaignId="c1" history={history} />)
    await screen.findByRole('img', { name: /Actual and Forecast/ })
    view.rerender(<QueryClientProvider client={view.client}><CampaignInsights orgId="org-2" token="token-2" campaignId="c1" history={history} /></QueryClientProvider>)
    expect(await screen.findByRole('img', { name: /Actual and Forecast/ })).toBeInTheDocument()
    expect(getForecasts).toHaveBeenLastCalledWith('token-2', 'c1')
  })
})
