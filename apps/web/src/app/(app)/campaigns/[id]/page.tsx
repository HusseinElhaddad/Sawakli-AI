'use client'

import { useState } from 'react'
import { useParams } from 'next/navigation'
import Link from 'next/link'
import { ArrowLeft } from 'lucide-react'
import { useCampaign, useCampaignHistory } from '@/hooks/useCampaigns'
import { useRequireSession } from '@/hooks/useSession'
import { ApiError } from '@/lib/api-client'
import { PlatformBadge, StatusBadge } from '@/features/dashboard/components/Badges'
import { ErrorState, LoadingState } from '@/features/dashboard/components/DataState'
import { formatDate, formatMoney, NO_VALUE } from '@/features/dashboard/format'
import { fetchWindow, localToday } from '@/features/dashboard/aggregate'
import { HistoryChart } from '@/features/dashboard/components/HistoryChart'
import { CampaignInsights } from '@/features/forecasts/CampaignInsights'

export default function CampaignDetailPage() {
  const params = useParams()
  const id = typeof params.id === 'string' ? params.id : ''
  const session = useRequireSession()
  const [range] = useState(() => fetchWindow(localToday()))
  const campaign = useCampaign(session?.organization.id, session?.access_token, id)
  const history = useCampaignHistory(session?.organization.id, session?.access_token, id, range)
  if (campaign.isError && campaign.error instanceof ApiError && [404, 422].includes(campaign.error.status)) return <div className="data-state"><strong>Campaign not found.</strong><p>It may have been removed, or it belongs to another workspace.</p><Link className="btn btn-secondary" href="/campaigns"><ArrowLeft /> Back to campaigns</Link></div>
  if (campaign.isError) return <ErrorState error={campaign.error} onRetry={() => void campaign.refetch()} />
  if (campaign.isPending || !campaign.data || !session) return <LoadingState label="Loading campaign details…" />
  const item = campaign.data
  const details = [
    { label: 'Objective', value: item.objective ?? NO_VALUE },
    { label: 'Budget', value: formatMoney(item.budget) },
    { label: 'Start date', value: item.start_date ? formatDate(item.start_date) : NO_VALUE },
    { label: 'End date', value: item.end_date ? formatDate(item.end_date) : NO_VALUE },
  ]
  return <div className="campaign-detail">
    <div className="breadcrumb"><Link href="/campaigns"><ArrowLeft /> Campaigns</Link><span>/</span><span>{item.name}</span></div>
    <div className="card campaign-overview"><div className="campaign-heading"><h1>{item.name}</h1><PlatformBadge platform={item.platform} /><StatusBadge status={item.status} /></div><dl className="campaign-facts">{details.map((detail) => <div key={detail.label}><dt>{detail.label}</dt><dd>{detail.value}</dd></div>)}</dl><p className="campaign-overview-note">View aggregate results in the <Link href="/campaigns">campaign table</Link>.</p></div>
    {history.isError ? <ErrorState error={history.error} onRetry={() => void history.refetch()} /> : history.isPending ? <LoadingState label="Loading performance history…" /> : history.data.length === 0 ? <div className="card"><h2>Performance history</h2><p>No daily performance data is available in the last 365 days.</p></div> : <HistoryChart rows={history.data} />}
    <CampaignInsights key={`${session.organization.id}:${id}`} orgId={session.organization.id} token={session.access_token} campaignId={id} history={history.isSuccess ? history.data : null} />
  </div>
}
