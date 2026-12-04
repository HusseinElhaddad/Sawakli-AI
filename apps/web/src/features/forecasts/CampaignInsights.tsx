'use client'

import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { DailyMetric } from '@/types'
import { getCampaignAnomalies, getForecasts } from './api'
import { ForecastComparison } from './ForecastComparison'

export function CampaignInsights({ orgId, token, campaignId, history }: { orgId: string; token: string; campaignId: string; history: readonly DailyMetric[] | null }) {
  const [offset, setOffset] = useState(0)
  const forecast = useQuery({ queryKey: ['ai-forecasts', orgId, campaignId], queryFn: () => getForecasts(token, campaignId), refetchInterval: (query) => query.state.data?.state === 'processing' || query.state.data?.refreshing ? 15000 : false })
  const anomalies = useQuery({ queryKey: ['ai-anomalies', orgId, campaignId, offset], queryFn: () => getCampaignAnomalies(token, campaignId, offset), refetchInterval: (query) => query.state.data?.state === 'processing' || query.state.data?.refreshing ? 15000 : false })
  return <>
    <section aria-label="Forecast" className={forecast.data?.state === 'ready' && forecast.data.data.length > 0 && history !== null ? '' : 'card campaign-insight-state'}>
      {!(forecast.data?.state === 'ready' && forecast.data.data.length > 0 && history !== null) && <h2>Actual vs forecast</h2>}
      {forecast.isPending && <p role="status">Loading forecast…</p>}
      {forecast.isError && <div role="alert"><p>Forecast could not be loaded.</p><button className="btn btn-secondary" onClick={() => void forecast.refetch()}>Retry</button></div>}
      {!forecast.isError && forecast.data && <>
        {forecast.data.refreshing && <p role="status">Analysis is updating; the latest completed results are shown when available.</p>}
        {forecast.data.state === 'processing' && <p role="status">Analysis is processing. Forecasts will appear when it finishes.</p>}
        {forecast.data.state === 'no_data' && <p>No forecast is available yet. Add campaign data and run an analysis.</p>}
        {forecast.data.state === 'failed' && <p role="alert">Analysis failed. Please retry the analysis.</p>}
        {forecast.data.state !== 'ready' && <button className="btn btn-secondary" onClick={() => void forecast.refetch()}>Refresh forecast status</button>}
        {forecast.data.state === 'ready' && <>
          {forecast.data.warnings.includes('insufficient_history') && <p>Some campaigns do not have enough history for a forecast.</p>}
          {forecast.data.campaigns_without_forecast.includes(campaignId) && <p>This campaign does not have enough history for a forecast.</p>}
          {forecast.data.data.length === 0 ? <p>No forecast is available for this campaign.</p> : history === null ? <p>Campaign history must load before actual values can be compared with the forecast.</p> : <ForecastComparison history={history} forecasts={forecast.data.data} />}
        </>}
      </>}
    </section>
    <section className="card campaign-insight-state" aria-labelledby="campaign-insights-title">
      <h2 id="campaign-insights-title">Related anomalies</h2>
      {anomalies.isPending && <p role="status">Loading related anomalies…</p>}
      {anomalies.isError && <div role="alert"><p>Related anomalies could not be loaded.</p><button className="btn btn-secondary" onClick={() => void anomalies.refetch()}>Retry</button></div>}
      {!anomalies.isError && anomalies.data && <>
        {anomalies.data.state === 'processing' && <p role="status">Analysis is processing.</p>}
        {anomalies.data.state === 'failed' && <p role="alert">Analysis failed. Please retry the analysis.</p>}
        {anomalies.data.state === 'no_data' && <p>No analysis results are available yet.</p>}
        {anomalies.data.state !== 'ready' && <button className="btn btn-secondary" onClick={() => void anomalies.refetch()}>Refresh anomaly status</button>}
        {anomalies.data.state === 'ready' && <>
          {anomalies.data.refreshing && <p role="status">Showing the latest completed results while analysis updates.</p>}
          {anomalies.data.data.length === 0 ? <p>No anomalies were found for this campaign.</p> : <ul className="campaign-anomalies">{anomalies.data.data.map((item) => <li key={item.id}>{item.metric_name} was {item.direction === 'above' ? 'above' : 'below'} its expected level. Severity: {item.severity}; detected {item.detected_at.slice(0, 10)} UTC.</li>)}</ul>}
          {anomalies.data.data.length > 0 || offset > 0 ? <div className="campaign-pagination"><button className="btn btn-secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous</button><button className="btn btn-secondary" disabled={anomalies.data.data.length < 50} onClick={() => setOffset(offset + 50)}>Next</button></div> : null}
        </>}
      </>}
    </section>
  </>
}
