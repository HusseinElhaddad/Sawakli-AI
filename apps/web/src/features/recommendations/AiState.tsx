import type { AiEnvelope } from './api'

export function AiState({ envelope, onRefresh }: { envelope: AiEnvelope<unknown>; onRefresh?: () => void }) {
  return <>
    {envelope.refreshing && <p role="status">Analysis is updating. The latest completed results are shown when available.</p>}
    {envelope.state === 'processing' && <p role="status">Analysis is processing. Results will appear when it finishes.</p>}
    {envelope.state === 'no_data' && <p>No analysis results are available yet. Results will appear here after an analysis completes.</p>}
    {envelope.state === 'failed' && <p role="alert">The latest analysis failed. Results will appear after a successful analysis.</p>}
    {envelope.state !== 'ready' && onRefresh && <button className="btn btn-secondary" onClick={onRefresh}>Refresh analysis status</button>}
    {envelope.state === 'ready' && envelope.warnings.includes('insufficient_history') && <p>Some campaigns have insufficient history for analysis.</p>}
    {envelope.state === 'ready' && envelope.omissions.length > 0 && <p>Some campaigns were omitted because their required history was unavailable.</p>}
  </>
}
