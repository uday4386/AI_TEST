/** Display formatting helpers (pure, unit-tested). */

const DATE_TIME = new Intl.DateTimeFormat(undefined, {
  dateStyle: 'medium',
  timeStyle: 'short',
})

function parseDate(value: string | null | undefined): Date | null {
  if (!value) {
    return null
  }
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : date
}

export function formatDateTime(value: string | null | undefined): string {
  const date = parseDate(value)
  return date ? DATE_TIME.format(date) : '—'
}

export function formatRelativeTime(value: string | null | undefined): string {
  const date = parseDate(value)
  if (!date) {
    return '—'
  }
  const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })
  const seconds = Math.round((date.getTime() - Date.now()) / 1000)
  const abs = Math.abs(seconds)
  if (abs < 60) {
    return rtf.format(seconds, 'second')
  }
  if (abs < 3600) {
    return rtf.format(Math.round(seconds / 60), 'minute')
  }
  if (abs < 86_400) {
    return rtf.format(Math.round(seconds / 3600), 'hour')
  }
  return rtf.format(Math.round(seconds / 86_400), 'day')
}

export function formatLatency(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) {
    return '—'
  }
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${ms.toFixed(1)} ms`
}

export function formatUptime(totalSeconds: number): string {
  const seconds = Math.max(0, Math.floor(totalSeconds))
  const days = Math.floor(seconds / 86_400)
  const hours = Math.floor((seconds % 86_400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  const secs = seconds % 60
  const parts: string[] = []
  if (days) parts.push(`${days}d`)
  if (hours) parts.push(`${hours}h`)
  if (minutes) parts.push(`${minutes}m`)
  if (!days && !hours) parts.push(`${secs}s`)
  return parts.join(' ')
}

/** Keep long URLs/ids readable in table cells. */
export function truncateMiddle(text: string, max = 56): string {
  if (text.length <= max) {
    return text
  }
  const keep = Math.floor((max - 1) / 2)
  return `${text.slice(0, keep)}…${text.slice(-keep)}`
}

/** `ai_provider` -> `AI provider`, `not_configured` -> `not configured`. */
export function humanize(key: string): string {
  return key.replaceAll('_', ' ')
}
