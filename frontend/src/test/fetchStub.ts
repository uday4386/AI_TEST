/**
 * Minimal fetch stub for component tests.
 *
 * Routes are matched on `METHOD + pathname` (the stubbed client never sees
 * query strings for matching). Responses are duck-typed plain objects —
 * exactly the surface `apiFetch` uses (`ok/status/statusText/headers.get/
 * json/text`) — so no global Response polyfill is needed in jsdom.
 */

import { vi } from 'vitest'

export interface StubRoute {
  /** HTTP method; defaults to matching any method. */
  method?: string
  /** Exact pathname match, or a regex tested against the pathname. */
  match: string | RegExp
  status?: number
  /** JSON-serialised body (default null). */
  body?: unknown
  /** Raw text body — wins over `body` (e.g. non-JSON error pages). */
  rawText?: string
  /** Value returned by `x-request-id` header lookups. */
  requestId?: string | null
}

export interface StubCall {
  url: string
  init?: RequestInit
}

export function stubFetch(routes: StubRoute[]): { calls: StubCall[] } {
  const calls: StubCall[] = []
  const impl = vi.fn(async (input: unknown, init?: RequestInit) => {
    const url = String(input)
    calls.push({ url, init })
    const pathname = url.split('?')[0]
    const method = init?.method ?? 'GET'
    const route = routes.find((candidate) => {
      const methodMatches = candidate.method
        ? candidate.method === method
        : true
      const pathMatches =
        typeof candidate.match === 'string'
          ? candidate.match === pathname
          : candidate.match.test(pathname)
      return methodMatches && pathMatches
    })
    if (!route) {
      throw new Error(`No stub route for ${method} ${url}`)
    }

    const status = route.status ?? 200
    const headers = {
      get: (name: string) =>
        name.toLowerCase() === 'x-request-id'
          ? (route.requestId ?? null)
          : null,
    }

    if (status === 204) {
      return {
        ok: true,
        status,
        statusText: 'No Content',
        headers,
        async json() {
          throw new Error('204 responses carry no body')
        },
        async text() {
          return ''
        },
      }
    }

    const text = route.rawText ?? JSON.stringify(route.body ?? null)
    return {
      ok: status >= 200 && status < 300,
      status,
      statusText: '',
      headers,
      async json() {
        return JSON.parse(text)
      },
      async text() {
        return text
      },
    }
  })
  vi.stubGlobal('fetch', impl)
  return { calls }
}

export function restoreFetch(): void {
  vi.unstubAllGlobals()
}
