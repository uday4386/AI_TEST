import type { ConnectivityResult } from '../api/types'
import { formatLatency, formatRelativeTime, humanize } from '../lib/format'

export type BadgeTone = 'ok' | 'error' | 'warn' | 'info' | 'neutral'

const TONE_FOR_STATUS: Record<string, BadgeTone> = {
  // application status
  active: 'ok',
  paused: 'warn',
  archived: 'neutral',
  // dependency check status
  configured: 'info',
  not_configured: 'neutral',
  // exploration status (M5)
  queued: 'info',
  running: 'info',
  completed: 'ok',
  failed: 'error',
  cancelled: 'neutral',
  // scenario lifecycle (M5)
  draft: 'neutral',
  approved: 'ok',
  rejected: 'error',
  // generic
  ok: 'ok',
  error: 'error',
  degraded: 'warn',
  // auth methods / types
  form: 'info',
  basic: 'info',
  token: 'info',
  password: 'info',
}

export function StatusBadge({ status }: { status: string }) {
  const tone = TONE_FOR_STATUS[status] ?? 'neutral'
  return <span className={`badge badge-${tone}`}>{humanize(status)}</span>
}

/** Reachability pill for a connectivity probe result (or "never verified"). */
export function VerificationBadge({
  result,
  showDetail = false,
}: {
  result: ConnectivityResult | null
  showDetail?: boolean
}) {
  if (!result) {
    return <span className="badge badge-neutral">never verified</span>
  }
  if (!result.reachable) {
    return <span className="badge badge-error">unreachable</span>
  }
  const detail = showDetail
    ? ` · ${result.status_code ?? '?'} · ${formatLatency(result.latency_ms)} · ${formatRelativeTime(result.checked_at)}`
    : ''
  return (
    <span className="badge badge-ok" title={result.error ?? undefined}>
      reachable{detail}
    </span>
  )
}
