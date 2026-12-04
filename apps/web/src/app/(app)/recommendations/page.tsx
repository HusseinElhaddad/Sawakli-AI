'use client'

import { useState } from 'react'
import Link from 'next/link'
import { ArrowUpRight } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { useRequireSession } from '@/hooks/useSession'
import type { Session } from '@/lib/session'
import { AiState } from '@/features/recommendations/AiState'
import { confidenceLabel, evidenceLines, getRecommendations, PAGE_SIZE } from '@/features/recommendations/api'

export default function RecommendationsPage() {
  const session = useRequireSession()
  return <RecommendationList key={session?.organization.id ?? 'no-session'} session={session} />
}

function RecommendationList({ session }: { session: Session | null }) {
  const [offset, setOffset] = useState(0)
  const org = session?.organization.id
  const token = session?.access_token
  const query = useQuery({ queryKey: ['ai-recommendations', org, offset], queryFn: () => getRecommendations(token ?? '', offset), enabled: !!org && !!token, refetchInterval: (query) => query.state.data?.state === 'processing' || query.state.data?.refreshing ? 15000 : false })

  return <section className="insights-page" aria-labelledby="recommendations-title">
    <header className="insights-page-header"><h2 id="recommendations-title">Recommendations</h2><p>Review suggested actions and the evidence behind them.</p></header>
    {(!session || query.isPending) && <div className="card insights-state" role="status">Loading recommendations…</div>}
    {query.isError && <div className="card insights-state" role="alert"><p>Recommendations could not be loaded.</p><button className="btn btn-secondary" onClick={() => void query.refetch()}>Retry</button></div>}
    {!query.isError && query.data && <>
      {(query.data.state !== 'ready' || query.data.refreshing || query.data.warnings.includes('insufficient_history') || query.data.omissions.length > 0) && <div className="card insights-state"><AiState envelope={query.data} onRefresh={() => void query.refetch()} /></div>}
      {query.data.state === 'ready' && <>
        {query.data.data.length === 0 ? <div className="card insights-state"><p>No recommendations are available on this page.</p></div> : <div className="recommendation-list">{query.data.data.map((r) => {
          const evidence = evidenceLines(r.evidence)
          return <article key={r.id} className="card recommendation-card">
            <div className="recommendation-card-header"><p className="recommendation-context">{r.campaign_name ?? 'Campaign name unavailable'}</p><span className="recommendation-status">{r.status.replace(/_/g, ' ')}</span></div>
            <h2><Link href={`/recommendations/${r.id}`}>{r.problem}</Link></h2>
            <p className="recommendation-meta"><span>Confidence: {confidenceLabel(r.confidence_score)}</span><span>Risk: {r.risk_rating ?? 'Unavailable'}</span><span>Severity: {r.severity ?? 'Unavailable'}</span></p>
            <div className="recommendation-summary"><div><strong>Evidence</strong><p>{evidence[0] ?? 'Evidence is unavailable.'}</p></div><div><strong>Suggested action</strong><p>{r.suggested_action ?? 'Unavailable'}</p></div></div>
            <Link className="insights-link recommendation-action" href={`/recommendations/${r.id}`}>View details <ArrowUpRight size={16} aria-hidden="true" /></Link>
          </article>
        })}</div>}
        {(offset > 0 || query.data.data.length === PAGE_SIZE) && <nav className="insights-pagination" aria-label="Recommendations pagination"><button className="btn btn-secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</button><span>Page {Math.floor(offset / PAGE_SIZE) + 1}</span><button className="btn btn-secondary" disabled={query.data.data.length < PAGE_SIZE} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button></nav>}
      </>}
    </>}
  </section>
}
