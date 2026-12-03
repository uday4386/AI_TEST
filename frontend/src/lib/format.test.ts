import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  formatDateTime,
  formatLatency,
  formatRelativeTime,
  formatUptime,
  humanize,
  truncateMiddle,
} from './format'

describe('format helpers', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('formats latency in ms/s with an em dash for null', () => {
    expect(formatLatency(42.89)).toBe('42.9 ms')
    expect(formatLatency(1500)).toBe('1.50 s')
    expect(formatLatency(null)).toBe('—')
    expect(formatLatency(undefined)).toBe('—')
  })

  it('formats uptime', () => {
    expect(formatUptime(65)).toBe('1m 5s')
    expect(formatUptime(3661)).toBe('1h 1m')
    expect(formatUptime(90_061)).toBe('1d 1h 1m')
    expect(formatUptime(-5)).toBe('0s')
  })

  it('formats relative time against a fixed clock', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-12-03T12:00:00Z'))
    expect(formatRelativeTime('2026-12-03T11:58:00Z')).toBe('2 minutes ago')
    expect(formatRelativeTime('2026-12-01T12:00:00Z')).toBe('2 days ago')
    expect(formatRelativeTime(null)).toBe('—')
  })

  it('formats absolute datetimes and tolerates junk', () => {
    expect(formatDateTime(null)).toBe('—')
    expect(formatDateTime('not-a-date')).toBe('—')
    expect(formatDateTime('2026-12-03T12:00:00Z')).toContain('2026')
  })

  it('humanizes snake_case keys', () => {
    expect(humanize('not_configured')).toBe('not configured')
    expect(humanize('credential_vault')).toBe('credential vault')
  })

  it('truncates long strings around the middle', () => {
    expect(truncateMiddle('short')).toBe('short')
    const long = 'a'.repeat(30) + 'b'.repeat(30)
    const truncated = truncateMiddle(long, 21)
    expect(truncated).toHaveLength(21)
    expect(truncated.startsWith('aaa')).toBe(true)
    expect(truncated.endsWith('bbb')).toBe(true)
    expect(truncated).toContain('…')
  })
})
