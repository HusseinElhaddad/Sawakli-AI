import { describe, expect, it, vi } from 'vitest'
import { apiRequest } from '@/lib/api-client'
import { decimalValue, getCampaignAnomalies, getForecasts } from '@/features/forecasts/api'

vi.mock('@/lib/api-client', () => ({ apiRequest: vi.fn().mockResolvedValue({}) }))

describe('campaign AI API requests', () => {
  it('sends bearer token and campaign filter with pagination, never an organization parameter', async () => {
    await getForecasts('test-token', 'campaign-id')
    expect(apiRequest).toHaveBeenCalledWith('/api/forecasts?campaign_id=campaign-id', { accessToken: 'test-token' })
    await getCampaignAnomalies('test-token', 'campaign-id', 50)
    expect(apiRequest).toHaveBeenCalledWith('/api/anomalies?campaign_id=campaign-id&limit=50&offset=50', { accessToken: 'test-token' })
  })
  it('rejects malformed numbers instead of presenting a zero or NaN forecast', () => {
    expect(decimalValue('12.50')).toBe(12.5)
    expect(() => decimalValue('')).toThrow()
    expect(() => decimalValue('NaN')).toThrow()
  })
})
