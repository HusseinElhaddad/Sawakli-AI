'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { ArrowLeft } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { useRequireSession } from '@/hooks/useSession'
import { AiState } from '@/features/recommendations/AiState'
import { confidenceLabel, evidenceLines, findRecommendation } from '@/features/recommendations/api'

export default function RecommendationDetailPage() {
  const params = useParams()
  const id = typeof params.id === 'string' ? params.id : ''
  const session = useRequireSession()
  const org = session?.organization.id
  const token = session?.access_token
  const query = useQuery({ queryKey: ['ai-recommendation', org, id], queryFn: () => findRecommendation(token ?? '', id), enabled: !!org && !!token && !!id, refetchInterval: (query) => query.state.data?.envelope.state === 'processing' || query.state.data?.envelope.refreshing ? 15000 : false })

  return <section className="insights-page recommendation-detail" aria-labelledby="recommendation-title">
    <Link className="insights-back" href="/recommendations"><ArrowLeft aria-hidden="true" /> Back to recommendations</Link>
    <header className="insights-page-header"><h2 id="recommendation-title">Recommendation details</h2><p>Understand the issue, supporting evidence, and suggested action.</p></header>
    {(!session || query.isPending) && <div className="card insights-state" role="status">Loading recommendation…</div>}
    {query.isError && <div className="card insights-state" role="alert"><p>Recommendation could not be loaded.</p><button className="btn btn-secondary" onClick={() => void query.refetch()}>Retry</button></div>}
    {!query.isError && query.data && <>
      {(query.data.envelope.state !== 'ready' || query.data.envelope.refreshing || query.data.envelope.warnings.includes('insufficient_history') || query.data.envelope.omissions.length > 0) && <div className="card insights-state"><AiState envelope={query.data.envelope} onRefresh={() => void query.refetch()} /></div>}
      {query.data.envelope.state === 'ready' && (query.data.recommendation ? (() => {
        const r = query.data.recommendation
        const evidence = evidenceLines(r.evidence)
        return <article className="card recommendation-card recommendation-detail-card">
          <div className="recommendation-card-header"><p className="recommendation-context">{r.campaign_name ?? 'Campaign name unavailable'}</p><span className="recommendation-status">{r.status.replace(/_/g, ' ')}</span></div>
          <h3>{r.problem}</h3>
          <p className="recommendation-meta"><span>Confidence: {confidenceLabel(r.confidence_score)}</span><span>Risk: {r.risk_rating ?? 'Unavailable'}</span><span>Severity: {r.severity ?? 'Unavailable'}</span></p>
          <section className="recommendation-detail-section"><h3>Evidence</h3>{evidence.length ? <ul>{evidence.map((line, index) => <li key={index}>{line}</li>)}</ul> : <p>Evidence is unavailable.</p>}</section>
          <section className="recommendation-detail-section"><h3>Suggested action</h3><p>{r.suggested_action ?? 'Unavailable'}</p></section>
          <p className="recommendation-footnote">Recommendations are informational. Decisions are not available here.</p>
        </article>
      })() : <div className="card insights-state"><p>Recommendation not found in the latest analysis.</p><Link className="insights-link" href="/recommendations">View recommendations</Link></div>)}
    </>}
  </section>
}
