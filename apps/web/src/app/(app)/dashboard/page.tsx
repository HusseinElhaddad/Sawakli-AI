'use client'

import { Suspense } from 'react'
import { LineChart } from 'lucide-react'
import Link from 'next/link'
import { daysInRange } from '@/features/dashboard/aggregate'
import { DataThrough, EmptyState, ErrorState, LoadingState, NoDataInWindow } from '@/features/dashboard/components/DataState'
import { FilterBar } from '@/features/dashboard/components/FilterBar'
import { KpiCards } from '@/features/dashboard/components/KpiCards'
import { NeedsAttention } from '@/features/dashboard/components/NeedsAttention'
import { useCampaignPerformance } from '@/features/dashboard/useCampaignPerformance'
import { useDashboardFilters } from '@/features/dashboard/useDashboardFilters'
import { InsightsPanels } from '@/features/recommendations/InsightsPanels'

function LivePerformance() {
  const [filters, setFilters] = useDashboardFilters()
  const view = useCampaignPerformance(filters)
  return <section aria-label="Campaign performance">
    <FilterBar filters={filters} onChange={setFilters} />
    {view.status === 'loading' && <LoadingState />}
    {view.status === 'error' && <ErrorState error={view.error} onRetry={view.retry} />}
    {view.status === 'empty' && <EmptyState />}
    {view.status === 'no-data' && <NoDataInWindow fetchRange={view.fetchRange} />}
    {view.status === 'ready' && <><DataThrough latest={view.latest} range={view.range} isRefreshing={view.isRefreshing} />
      {view.rows.length === 0 ? <p className="muted-line">No campaigns match these filters.</p> : view.current.days === 0 ? <p className="muted-line">The selected campaigns have no data in this range.</p> : <KpiCards current={view.current} previous={view.previous} periodDays={daysInRange(view.range)} />}
      <NeedsAttention rows={view.rows} filters={filters} />
    </>}
  </section>
}

export default function DashboardPage() {
  return <Suspense fallback={<LoadingState />}><LivePerformance />
    <div className="card"><div className="card-header"><LineChart /> Performance Overview</div><div className="chart-placeholder">Performance overview chart is not yet available. <Link href="/campaigns">View campaigns</Link></div></div>
    <InsightsPanels />
  </Suspense>
}
