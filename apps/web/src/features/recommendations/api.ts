import { apiRequest } from '@/lib/api-client'

export type AiEnvelope<T> = {
  state: 'processing' | 'no_data' | 'failed' | 'ready'
  refreshing: boolean
  run: { id: string; status: string; as_of: string | null; completed_at: string | null } | null
  warnings: string[]
  omissions: { campaign_id: string; reason: string | null; window_start: string | null; window_end: string | null; omitted_rule_ids: string[] }[]
  error_code: string | null
  data: T[]
}
export type AnomalyOutput = { id: string; campaign_id: string; metric_name: string; detected_at: string; anomaly_score: string; severity: 'low' | 'medium' | 'high'; direction: 'above' | 'below'; created_at: string }
export type RecommendationOutput = {
  id: string; campaign_id: string; campaign_name: string | null; source_anomaly_id: string | null
  problem: string; evidence: unknown; suggested_action: string | null; confidence_score: string | null
  risk_rating: 'low' | 'medium' | 'high' | null; severity: number | null
  status: 'pending' | 'approved' | 'rejected' | 'marked_done' | 'needs_review'; created_at: string
}
export const PAGE_SIZE = 50

function queryPath(path: string, params: Record<string, string | undefined>): string {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) if (value !== undefined) query.set(key, value)
  return `${path}?${query}`
}
export function getAnomalies(token: string, offset: number, campaignId?: string): Promise<AiEnvelope<AnomalyOutput>> {
  return apiRequest(queryPath('/api/anomalies', { limit: String(PAGE_SIZE), offset: String(offset), campaign_id: campaignId }), { accessToken: token })
}
export function getRecommendations(token: string, offset: number, campaignId?: string): Promise<AiEnvelope<RecommendationOutput>> {
  return apiRequest(queryPath('/api/recommendations', { limit: String(PAGE_SIZE), offset: String(offset), campaign_id: campaignId }), { accessToken: token })
}

/** API-05 has no individual recommendation endpoint; search the current run, page by page. */
export async function findRecommendation(token: string, id: string): Promise<{ envelope: AiEnvelope<RecommendationOutput>; recommendation: RecommendationOutput | null }> {
  let offset = 0
  let runId: string | null | undefined
  while (true) {
    const envelope = await getRecommendations(token, offset)
    if (offset > 0 && (envelope.state !== 'ready' || envelope.run?.id !== runId)) throw new Error('Analysis changed while loading recommendations')
    if (envelope.state !== 'ready') return { envelope, recommendation: null }
    runId = envelope.run?.id ?? null
    const recommendation = envelope.data.find((item) => item.id === id)
    if (recommendation || envelope.data.length < PAGE_SIZE) return { envelope, recommendation: recommendation ?? null }
    offset += PAGE_SIZE
  }
}

export function evidenceLines(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string' && item.trim().length > 0) : []
}

export function confidenceLabel(value: string | null): string {
  if (value === null || value.trim() === '') return 'Unavailable'
  const number = Number(value)
  return Number.isFinite(number) && number >= 0 && number <= 1 ? `${Math.round(number * 100)}%` : 'Unavailable'
}
