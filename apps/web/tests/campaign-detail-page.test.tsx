import { fireEvent, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import CampaignDetailPage from '@/app/(app)/campaigns/[id]/page'
import { ApiError } from '@/lib/api-client'
import { getSession } from '@/lib/session'
import { getCampaign, getCampaigns, getCampaignMetrics } from '@/services/campaigns.service'
import { getCampaignAnomalies, getForecasts } from '@/features/forecasts/api'
import { ALPHA, SESSION } from './helpers/dashboard-fixtures'
import { renderWithClient } from './helpers/render'

const nav = vi.hoisted(() => ({ id: 'c1' }))

vi.mock('next/navigation', () => ({ useParams: () => ({ id: nav.id }), useRouter: () => ({ replace: vi.fn() }) }))
vi.mock('@/lib/session', () => ({ getSession: vi.fn(), clearSession: vi.fn() }))
vi.mock('@/lib/auth-redirect', () => ({ redirectToLogin: vi.fn() }))
vi.mock('@/features/forecasts/api', async (original) => ({ ...(await original<typeof import('@/features/forecasts/api')>()), getCampaignAnomalies: vi.fn(), getForecasts: vi.fn() }))
vi.mock('@/services/campaigns.service', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/services/campaigns.service')>()),
  getCampaign: vi.fn(),
  getCampaigns: vi.fn(),
  getCampaignMetrics: vi.fn(),
}))

describe('Campaign detail page (UI-04 minimal fix)', () => {
  beforeEach(() => {
    nav.id = 'c1'
    vi.mocked(getSession).mockReturnValue(SESSION)
    vi.mocked(getCampaignMetrics).mockResolvedValue([])
    const state = { state: 'ready' as const, refreshing: false, run: null, warnings: [], omissions: [], error_code: null, data: [] }
    vi.mocked(getCampaignAnomalies).mockResolvedValue(state)
    vi.mocked(getForecasts).mockResolvedValue({ ...state, campaigns_without_forecast: [] })
  })

  afterEach(() => vi.clearAllMocks())

  it('shows the real campaign header and an empty history state', async () => {
    vi.mocked(getCampaign).mockResolvedValue(ALPHA)
    renderWithClient(<CampaignDetailPage />)
    expect(await screen.findByRole('heading', { name: 'Alpha Push' })).toBeInTheDocument()
    expect(getCampaign).toHaveBeenCalledWith('org-1', 'c1', 'test-token')
    expect(screen.getByText('Sales')).toBeInTheDocument()
    expect(screen.getByText('1 May 2026')).toBeInTheDocument()
    expect(await screen.findByText(/No daily performance data/)).toBeInTheDocument()
  })

  it('shows API history for this campaign and permits choosing a metric', async () => {
    vi.mocked(getCampaign).mockResolvedValue(ALPHA)
    vi.mocked(getCampaignMetrics).mockResolvedValue([{ date: '2026-08-01', spend: 20, revenue: 40, clicks: 5, impressions: 100, conversions: 2, ctr: 0.05, cpc: 4, cpa: 10, roas: 2 }])
    renderWithClient(<CampaignDetailPage />)
    expect(await screen.findByRole('img', { name: /Spend over time/ })).toBeInTheDocument()
    expect(within(screen.getByRole('table', { hidden: true })).getByText('20.00')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Metric'), { target: { value: 'ctr' } })
    expect(screen.getByRole('img', { name: /CTR over time/ })).toBeInTheDocument()
    expect(within(screen.getByRole('table', { hidden: true })).getByText('5.00%')).toBeInTheDocument()
    expect(getCampaignMetrics).toHaveBeenCalledWith('org-1', 'c1', expect.objectContaining({ from: expect.any(String), to: expect.any(String) }), 'test-token')
  })

  it('shows an error when history fails', async () => {
    vi.mocked(getCampaign).mockResolvedValue(ALPHA)
    vi.mocked(getCampaignMetrics).mockRejectedValueOnce(new Error('Network failure')).mockResolvedValue([])
    renderWithClient(<CampaignDetailPage />)
    fireEvent.click(await screen.findByRole('button', { name: /retry/i }))
    expect(await screen.findByText(/No daily performance data/)).toBeInTheDocument()
  })

  it('still loads related anomalies when campaign history fails', async () => {
    vi.mocked(getCampaign).mockResolvedValue(ALPHA)
    vi.mocked(getCampaignMetrics).mockRejectedValue(new Error('Network failure'))
    vi.mocked(getCampaignAnomalies).mockResolvedValue({ state: 'ready', refreshing: false, run: null, warnings: [], omissions: [], error_code: null, data: [{ id: 'a1', campaign_id: 'c1', metric_name: 'cpa', detected_at: '2026-01-01T00:00:00Z', anomaly_score: '3.2', severity: 'high', direction: 'above', created_at: '2026-01-01T00:00:00Z' }] })
    renderWithClient(<CampaignDetailPage />)
    expect(await screen.findByText(/cpa was above/)).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: /retry/i })).toBeInTheDocument()
  })

  it('keeps unavailable ratios distinct from zero', async () => {
    vi.mocked(getCampaign).mockResolvedValue(ALPHA)
    vi.mocked(getCampaignMetrics).mockResolvedValue([{ date: '2026-08-01', spend: 0, revenue: 0, clicks: 0, impressions: 0, conversions: 0, ctr: null, cpc: null, cpa: null, roas: null }])
    renderWithClient(<CampaignDetailPage />)
    fireEvent.change(await screen.findByLabelText('Metric'), { target: { value: 'ctr' } })
    expect(screen.getByText('No CTR values are available for this period.')).toBeInTheDocument()
    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
  })

  it.each([
    ['missing or foreign campaign', 404],
    ['malformed id', 422],
  ])('shows not found for a %s and never another campaign', async (_case, status) => {
    nav.id = 'not-a-real-id'
    vi.mocked(getCampaign).mockRejectedValue(new ApiError('The requested resource could not be found.', status))
    renderWithClient(<CampaignDetailPage />)
    expect(await screen.findByText('Campaign not found.')).toBeInTheDocument()
    expect(screen.queryByText('Alpha Push')).not.toBeInTheDocument()
    expect(getCampaigns).not.toHaveBeenCalled()
  })
})
