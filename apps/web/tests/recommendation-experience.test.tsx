import { fireEvent, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { QueryClientProvider } from '@tanstack/react-query'
import RecommendationsPage from '@/app/(app)/recommendations/page'
import RecommendationDetailPage from '@/app/(app)/recommendations/[id]/page'
import { apiRequest } from '@/lib/api-client'
import { confidenceLabel, findRecommendation, getAnomalies, getRecommendations } from '@/features/recommendations/api'
import { renderWithClient } from './helpers/render'

const nav = vi.hoisted(() => ({ id: 'rec-1', org: 'org-1', token: 'test-token' }))
vi.mock('next/navigation', () => ({ useParams: () => ({ id: nav.id }) }))
vi.mock('@/hooks/useSession', () => ({ useRequireSession: () => ({ organization: { id: nav.org }, access_token: nav.token }) }))
vi.mock('@/lib/api-client', async (original) => ({ ...(await original<typeof import('@/lib/api-client')>()), apiRequest: vi.fn() }))

const row = { id: 'rec-1', campaign_id: 'c1', campaign_name: 'Example campaign', source_anomaly_id: null, problem: 'Cost increased', evidence: ['Cost rose'], suggested_action: 'Review budget', confidence_score: '0.82', risk_rating: 'medium', severity: 3, status: 'pending', created_at: '2026-01-01T00:00:00Z' }
const envelope = { state: 'ready', refreshing: false, run: { id: 'run-1' }, warnings: [], omissions: [], error_code: null, data: [row] }

describe('API-05 recommendation experience', () => {
  beforeEach(() => { vi.clearAllMocks(); nav.id = 'rec-1'; nav.org = 'org-1'; nav.token = 'test-token'; vi.mocked(apiRequest).mockResolvedValue(envelope) })
  it('uses authenticated, paginated API paths without a client-supplied organization', async () => {
    await getRecommendations('test-token', 50)
    expect(apiRequest).toHaveBeenCalledWith('/api/recommendations?limit=50&offset=50', { accessToken: 'test-token' })
    await getAnomalies('test-token', 0, 'campaign-1')
    expect(apiRequest).toHaveBeenCalledWith('/api/anomalies?limit=50&offset=0&campaign_id=campaign-1', { accessToken: 'test-token' })
  })
  it('shows real details and handles nullable fields without inventing values', async () => {
    renderWithClient(<RecommendationDetailPage />)
    expect(await screen.findByText('Cost rose')).toBeInTheDocument()
    expect(screen.getByText('Review budget')).toBeInTheDocument()
    expect(screen.getByText(/Confidence: 82%/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /approve|reject/i })).not.toBeInTheDocument()
    expect(confidenceLabel(null)).toBe('Unavailable')
  })
  it('shows processing rather than an empty success', async () => {
    vi.mocked(apiRequest).mockResolvedValue({ ...envelope, state: 'processing', data: [] })
    renderWithClient(<RecommendationsPage />)
    expect(await screen.findByText(/Analysis is processing/)).toBeInTheDocument()
    expect(screen.queryByText(/No recommendations are available/)).not.toBeInTheDocument()
  })
  it('shows the problem, evidence and action in the recommendation center', async () => {
    renderWithClient(<RecommendationsPage />)
    expect(await screen.findByText('Cost increased')).toBeInTheDocument()
    expect(screen.getByText('Cost rose')).toBeInTheDocument()
    expect(screen.getByText('Review budget')).toBeInTheDocument()
    expect(screen.getByText('Confidence: 82%')).toBeInTheDocument()
    expect(screen.getByText('Risk: medium')).toBeInTheDocument()
    expect(screen.getByText('Severity: 3')).toBeInTheDocument()
  })
  it('does not suggest an unavailable button for starting analysis', async () => {
    vi.mocked(apiRequest).mockResolvedValue({ ...envelope, state: 'no_data', data: [] })
    renderWithClient(<RecommendationsPage />)
    expect(await screen.findByText(/Results will appear here after an analysis completes/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /run analysis|start analysis/i })).not.toBeInTheDocument()
  })
  it('returns to the first page when switching workspaces', async () => {
    const many = Array.from({ length: 50 }, (_, index) => ({ ...row, id: `item-${index}` }))
    vi.mocked(apiRequest).mockImplementation(async (path) => String(path).includes('offset=50') ? { ...envelope, data: [] } : { ...envelope, data: many })
    const view = renderWithClient(<RecommendationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Next' }))
    expect(await screen.findByText('No recommendations are available on this page.')).toBeInTheDocument()
    nav.org = 'org-2'; nav.token = 'other-token'
    view.rerender(<QueryClientProvider client={view.client}><RecommendationsPage /></QueryClientProvider>)
    expect(await screen.findByText('Page 1')).toBeInTheDocument()
    expect(apiRequest).toHaveBeenLastCalledWith('/api/recommendations?limit=50&offset=0', { accessToken: 'other-token' })
  })
  it('shows errors and retries', async () => {
    vi.mocked(apiRequest).mockRejectedValueOnce(new Error('network')).mockResolvedValue(envelope)
    renderWithClient(<RecommendationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('Cost increased')).toBeInTheDocument()
  })
  it('scans pages and rejects a run change rather than mixing results', async () => {
    const many = Array.from({ length: 50 }, (_, i) => ({ ...row, id: `other-${i}` }))
    vi.mocked(apiRequest).mockResolvedValueOnce({ ...envelope, data: many }).mockResolvedValueOnce(envelope)
    expect((await findRecommendation('test-token', 'rec-1')).recommendation?.id).toBe('rec-1')
    vi.mocked(apiRequest).mockResolvedValueOnce({ ...envelope, data: many }).mockResolvedValueOnce({ ...envelope, run: { id: 'other-run' } })
    await expect(findRecommendation('test-token', 'rec-1')).rejects.toThrow('Analysis changed')
  })
  it('does not reuse a previous organization’s recommendation cache', async () => {
    vi.mocked(apiRequest).mockResolvedValueOnce(envelope).mockResolvedValueOnce({ ...envelope, data: [{ ...row, id: 'rec-2', problem: 'Different workspace result' }] })
    const view = renderWithClient(<RecommendationsPage />)
    expect(await screen.findByText('Cost increased')).toBeInTheDocument()
    nav.org = 'org-2'; nav.token = 'other-token'
    view.rerender(<QueryClientProvider client={view.client}><RecommendationsPage /></QueryClientProvider>)
    expect(await screen.findByText('Different workspace result')).toBeInTheDocument()
    expect(screen.queryByText('Cost increased')).not.toBeInTheDocument()
    expect(apiRequest).toHaveBeenLastCalledWith('/api/recommendations?limit=50&offset=0', { accessToken: 'other-token' })
  })
})
