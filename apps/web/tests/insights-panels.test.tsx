import { fireEvent, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { InsightsPanels } from '@/features/recommendations/InsightsPanels'
import { getAnomalies, getRecommendations, PAGE_SIZE, type AiEnvelope, type AnomalyOutput, type RecommendationOutput } from '@/features/recommendations/api'
import { renderWithClient } from './helpers/render'

vi.mock('@/hooks/useSession', () => ({ useSession: () => ({ organization: { id: 'org-1' }, access_token: 'test-token' }) }))
vi.mock('@/hooks/useCampaigns', () => ({ useCampaigns: () => ({ data: [{ id: 'campaign-1', name: 'Search campaign' }] }) }))
vi.mock('@/features/recommendations/api', async (original) => ({
  ...(await original<typeof import('@/features/recommendations/api')>()),
  getAnomalies: vi.fn(), getRecommendations: vi.fn(),
}))

const envelope: Omit<AiEnvelope<never>, 'data'> = { state: 'ready', refreshing: false, run: { id: 'run-1', status: 'SUCCESS', as_of: null, completed_at: null }, warnings: [], omissions: [], error_code: null }
const anomaly: AnomalyOutput = { id: 'anomaly-1', campaign_id: 'campaign-1', metric_name: 'cpa', detected_at: '2026-01-02T12:30:00Z', anomaly_score: '2.5', severity: 'high', direction: 'above', created_at: '2026-01-02T12:30:00Z' }
const recommendation: RecommendationOutput = { id: 'rec-1', campaign_id: 'campaign-1', campaign_name: 'Search campaign', source_anomaly_id: 'anomaly-1', problem: 'Acquisition cost increased', evidence: ['Cost rose'], suggested_action: 'Review the budget', confidence_score: '0.82', risk_rating: 'medium', severity: 3, status: 'pending', created_at: '2026-01-02T12:30:00Z' }

describe('dashboard AI insights', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(getAnomalies).mockResolvedValue({ ...envelope, data: [anomaly] })
    vi.mocked(getRecommendations).mockResolvedValue({ ...envelope, data: [recommendation] })
  })

  it('shows live alert context and a linked recommendation from the same run', async () => {
    renderWithClient(<InsightsPanels />)
    const alert = await screen.findByText('Cost per acquisition was above its expected level.')
    expect(alert).toBeInTheDocument()
    expect(screen.getByText('high severity')).toBeInTheDocument()
    expect(screen.getByText('Detected 2 Jan 2026, 12:30 UTC')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'View related recommendation' })).toHaveAttribute('href', '/recommendations/rec-1')
    expect(screen.getByText(/Confidence: 82%/)).toBeInTheDocument()
    expect(screen.getByText(/Review the budget/)).toBeInTheDocument()
    expect(getAnomalies).toHaveBeenCalledWith('test-token', 0)
  })

  it('does not link an alert to a recommendation from a different run', async () => {
    vi.mocked(getRecommendations).mockResolvedValue({ ...envelope, run: { id: 'run-2', status: 'SUCCESS', as_of: null, completed_at: null }, data: [recommendation] })
    renderWithClient(<InsightsPanels />)
    expect(await screen.findByText('Cost per acquisition was above its expected level.')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'View related recommendation' })).not.toBeInTheDocument()
  })

  it('treats timestamps without an offset as UTC', async () => {
    vi.mocked(getAnomalies).mockResolvedValue({ ...envelope, data: [{ ...anomaly, detected_at: '2026-01-02T12:30:00' }] })
    renderWithClient(<InsightsPanels />)
    expect(await screen.findByText('Detected 2 Jan 2026, 12:30 UTC')).toBeInTheDocument()
  })

  it('paginates anomalies with the current session token', async () => {
    vi.mocked(getAnomalies).mockImplementation(async (_token, offset) => ({ ...envelope, data: offset === 0 ? Array.from({ length: PAGE_SIZE }, (_, index) => ({ ...anomaly, id: `a-${index}` })) : [] }))
    renderWithClient(<InsightsPanels />)
    const region = await screen.findByRole('navigation', { name: 'Anomalies pagination' })
    fireEvent.click(within(region).getByRole('button', { name: 'Next' }))
    expect(await screen.findByText('No anomalies were found.')).toBeInTheDocument()
    expect(getAnomalies).toHaveBeenCalledWith('test-token', PAGE_SIZE)
  })
})
