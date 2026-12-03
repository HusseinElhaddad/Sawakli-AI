import { apiRequest } from '@/lib/api-client'

export type AiState = 'processing' | 'no_data' | 'failed' | 'ready'
export type AiEnvelope<T> = {
  state: AiState
  refreshing: boolean
  run: { id: string; status: string; as_of: string | null; completed_at: string | null } | null
  warnings: string[]
  omissions: { campaign_id: string; reason: string | null; window_start: string | null; window_end: string | null; omitted_rule_ids: string[] }[]
  error_code: string | null
  data: T[]
}
export type ForecastRow = { id: string; campaign_id: string; metric_name: string; forecast_date: string; value: string; ci_lower: string | null; ci_upper: string | null; model_used: string | null; created_at: string }
export type ForecastResponse = AiEnvelope<ForecastRow> & { campaigns_without_forecast: string[] }
export type AnomalyRow = { id: string; campaign_id: string; metric_name: string; detected_at: string; anomaly_score: string; severity: 'low' | 'medium' | 'high'; direction: 'above' | 'below'; created_at: string }

export function getForecasts(token: string, campaignId: string): Promise<ForecastResponse> {
  return apiRequest(`/api/forecasts?${new URLSearchParams({ campaign_id: campaignId })}`, { accessToken: token })
}

export function getCampaignAnomalies(token: string, campaignId: string, offset = 0): Promise<AiEnvelope<AnomalyRow>> {
  return apiRequest(`/api/anomalies?${new URLSearchParams({ campaign_id: campaignId, limit: '50', offset: String(offset) })}`, { accessToken: token })
}

export function decimalValue(value: string): number {
  const number = Number(value)
  if (value.trim() === '' || !Number.isFinite(number)) throw new Error('Invalid AI output value')
  return number
}
