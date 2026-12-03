/**
 * Thin typed fetch wrapper around the backend REST API.
 *
 * - Base URL is the relative `/api/v1` by default (dev-server proxies it to
 *   the backend), overridable via `VITE_API_BASE_URL`.
 * - Backend error bodies use the documented envelope
 *   `{"error": {code, message, details, request_id}}`; they are parsed into
 *   a typed `ApiError` so every screen can surface code + request id.
 */

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown
  readonly requestId: string | null

  constructor(
    status: number,
    code: string,
    message: string,
    details: unknown = null,
    requestId: string | null = null,
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
    this.requestId = requestId
  }
}

/** Type guard: is this error one of ours (with code/request id)? */
export function asApiError(error: unknown): ApiError | null {
  return error instanceof ApiError ? error : null
}

export type QueryParams = Record<
  string,
  string | number | boolean | undefined | null
>

export interface ApiFetchInit extends RequestInit {
  params?: QueryParams
  /** Extra status codes treated as success payloads (e.g. readiness 503). */
  allowStatuses?: number[]
}

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api/v1'

function buildUrl(path: string, params?: QueryParams): string {
  const url = `${BASE_URL}${path}`
  if (!params) {
    return url
  }
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value))
    }
  }
  const query = search.toString()
  return query ? `${url}?${query}` : url
}

interface ErrorEnvelope {
  error?: {
    code?: string
    message?: string
    details?: unknown
    request_id?: string | null
  }
}

function envelopeOf(value: unknown): ErrorEnvelope['error'] | null {
  if (typeof value === 'object' && value !== null && 'error' in value) {
    const error = (value as ErrorEnvelope).error
    if (typeof error === 'object' && error !== null) {
      return error
    }
  }
  return null
}

export async function apiFetch<T>(
  path: string,
  init: ApiFetchInit = {},
): Promise<T> {
  const { params, allowStatuses, headers, ...rest } = init
  const response = await fetch(buildUrl(path, params), {
    ...rest,
    headers: {
      Accept: 'application/json',
      ...(rest.body ? { 'Content-Type': 'application/json' } : {}),
      ...headers,
    },
  })

  const text = await response.text()
  let body: unknown = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = null
    }
  }

  if (!response.ok) {
    const fallbackMessage =
      response.statusText || `Request failed with status ${response.status}`
    const envelope = envelopeOf(body)
    if (envelope) {
      throw new ApiError(
        response.status,
        envelope.code ?? 'http_error',
        envelope.message ?? fallbackMessage,
        envelope.details ?? null,
        envelope.request_id ?? response.headers.get('x-request-id'),
      )
    }
    if (allowStatuses?.includes(response.status)) {
      // Non-envelope payload on an expected error status (e.g. readiness
      // reports `degraded` with HTTP 503) - hand it back to the caller.
      return body as T
    }
    throw new ApiError(
      response.status,
      'http_error',
      fallbackMessage,
      // Keep a snippet of non-JSON error bodies (proxies, crash pages) so
      // nothing is silently dropped.
      body ?? (text ? text.slice(0, 500) : null),
      response.headers.get('x-request-id'),
    )
  }

  if (response.status === 204) {
    return undefined as T
  }
  return body as T
}
