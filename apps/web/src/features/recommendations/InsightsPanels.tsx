'use client'

import Link from 'next/link'
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useCampaigns } from '@/hooks/useCampaigns'
import { useSession } from '@/hooks/useSession'
import type { Session } from '@/lib/session'
import { AiState } from './AiState'
import { confidenceLabel, getAnomalies, getRecommendations, PAGE_SIZE } from './api'

const metricNames: Record<string, string> = { spend: 'Spend', conversions: 'Conversions', revenue: 'Revenue', impressions: 'Impressions', clicks: 'Clicks', ctr: 'Click-through rate', cpc: 'Cost per click', cpa: 'Cost per acquisition', roas: 'Return on ad spend' }

function detectedLabel(value: string): string {
  // Backend timestamps without an offset represent UTC, not the browser's local timezone.
  const timestamp = /(?:z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`
  const date = new Date(timestamp)
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : `${new Intl.DateTimeFormat('en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC' }).format(date)} UTC`
}

export function InsightsPanels() {
  const session = useSession()
  return <InsightsContent key={session?.organization.id ?? 'no-session'} session={session} />
}

function InsightsContent({ session }: { session: Session | null }) {
  const org = session?.organization.id
  const token = session?.access_token
  const [offset, setOffset] = useState(0)
  const anomalies = useQuery({ queryKey: ['ai-anomalies', org, offset], queryFn: () => getAnomalies(token ?? '', offset), enabled: !!org && !!token, refetchInterval: (query) => query.state.data?.state === 'processing' || query.state.data?.refreshing ? 15000 : false })
  const recommendations = useQuery({ queryKey: ['ai-recommendations', org, 0], queryFn: () => getRecommendations(token ?? '', 0), enabled: !!org && !!token, refetchInterval: (query) => query.state.data?.state === 'processing' || query.state.data?.refreshing ? 15000 : false })
  const campaigns = useCampaigns(org, token)
  return <div className="insights-panels">
    <section className="card insights-panel" aria-labelledby="anomalies-heading">
      <div className="insights-panel-header"><div><h2 id="anomalies-heading">Anomaly alerts</h2><p>Unusual changes detected in your campaigns.</p></div></div>
      {(!session || anomalies.isPending) && <p role="status">Loading anomalies…</p>}
      {anomalies.isError && <div role="alert"><p>Anomalies could not be loaded.</p><button className="btn btn-secondary" onClick={() => void anomalies.refetch()}>Retry</button></div>}
      {!anomalies.isError && anomalies.data && <><AiState envelope={anomalies.data} onRefresh={() => void anomalies.refetch()} />{anomalies.data.state === 'ready' && <>
        {anomalies.data.data.length === 0 ? <p className="insights-empty">No anomalies were found.</p> : <ul className="insights-list">{anomalies.data.data.map((item) => {
          const sameRun = anomalies.data?.run?.id && anomalies.data.run.id === recommendations.data?.run?.id
          const related = sameRun && recommendations.data?.state === 'ready' ? recommendations.data.data.find((r) => r.source_anomaly_id === item.id) : undefined
          const campaign = campaigns.data?.find((c) => c.id === item.campaign_id)
          const metric = metricNames[item.metric_name.toLowerCase()] ?? item.metric_name.replace(/_/g, ' ')
          return <li key={item.id} className="insights-list-item">
            <div className="insights-item-heading"><strong>{campaign?.name ?? related?.campaign_name ?? 'Campaign name unavailable'}</strong><span className={`insights-severity insights-severity-${item.severity}`}>{item.severity} severity</span></div>
            <p>{metric} was {item.direction === 'above' ? 'above' : 'below'} its expected level.</p>
            <p className="insights-muted">Detected {detectedLabel(item.detected_at)}</p>
            {related && <p>{related.problem}</p>}
            <div className="insights-item-links"><Link className="insights-link" href={`/campaigns/${item.campaign_id}`}>View campaign</Link>{related ? <Link className="insights-link" href={`/recommendations/${related.id}`}>View related recommendation</Link> : <Link className="insights-link" href="/recommendations">Browse recommendations</Link>}</div>
          </li>
        })}</ul>}
        {(offset > 0 || anomalies.data.data.length === PAGE_SIZE) && <nav className="insights-pagination" aria-label="Anomalies pagination"><button className="btn btn-secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</button><span>Page {Math.floor(offset / PAGE_SIZE) + 1}</span><button className="btn btn-secondary" disabled={anomalies.data.data.length < PAGE_SIZE} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button></nav>}
      </>}</>}
    </section>
    <section className="card insights-panel" aria-labelledby="recommendations-heading">
      <div className="insights-panel-header"><div><h2 id="recommendations-heading">Recommendations</h2><p>Suggested actions based on your latest analysis.</p></div><Link className="insights-link" href="/recommendations">View all</Link></div>
      {(!session || recommendations.isPending) && <p role="status">Loading recommendations…</p>}
      {recommendations.isError && <div role="alert"><p>Recommendations could not be loaded.</p><button className="btn btn-secondary" onClick={() => void recommendations.refetch()}>Retry</button></div>}
      {!recommendations.isError && recommendations.data && <><AiState envelope={recommendations.data} onRefresh={() => void recommendations.refetch()} />{recommendations.data.state === 'ready' && <>
        {recommendations.data.data.length === 0 ? <p className="insights-empty">No recommendations were found.</p> : <ul className="insights-list">{recommendations.data.data.slice(0, 3).map((r) => <li key={r.id} className="insights-list-item">
          <p className="insights-muted">{r.campaign_name ?? 'Campaign name unavailable'}</p><h3><Link href={`/recommendations/${r.id}`}>{r.problem}</Link></h3>
          <p className="insights-muted">Confidence: {confidenceLabel(r.confidence_score)} · Risk: {r.risk_rating ?? 'Unavailable'} · Severity: {r.severity ?? 'Unavailable'}</p>
          <p><strong>Suggested action:</strong> {r.suggested_action ?? 'Unavailable'}</p><Link className="insights-link" href={`/recommendations/${r.id}`}>View details</Link>
        </li>)}</ul>}
      </>}</>}
    </section>
  </div>
}
