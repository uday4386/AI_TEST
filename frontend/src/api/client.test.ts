import { afterEach, describe, expect, it } from 'vitest'
import { restoreFetch, stubFetch } from '../test/fetchStub'
import { ApiError, apiFetch, asApiError } from './client'

describe('apiFetch', () => {
  afterEach(() => {
    restoreFetch()
  })

  it('returns the parsed JSON body for 2xx responses', async () => {
    stubFetch([{ match: '/api/v1/health', body: { status: 'ok' } }])
    await expect(apiFetch<unknown>('/health')).resolves.toEqual({
      status: 'ok',
    })
  })

  it('serialises query params, skipping empty values', async () => {
    const { calls } = stubFetch([
      { match: '/api/v1/applications', body: { items: [], total: 0 } },
    ])
    await apiFetch('/applications', {
      params: { limit: 20, offset: 0, include_archived: undefined, q: '' },
    })
    expect(calls[0].url).toBe('/api/v1/applications?limit=20&offset=0')
  })

  it('throws ApiError from the backend error envelope', async () => {
    stubFetch([
      {
        match: '/api/v1/applications',
        status: 422,
        body: {
          error: {
            code: 'invalid_target_url',
            message: 'target URL is outside the allowed scope',
            details: null,
            request_id: 'req-envelope',
          },
        },
        requestId: 'req-header',
      },
    ])
    const error: unknown = await apiFetch('/applications').catch(
      (caught: unknown) => caught,
    )
    expect(error).toBeInstanceOf(ApiError)
    const apiError = asApiError(error)
    expect(apiError?.status).toBe(422)
    expect(apiError?.code).toBe('invalid_target_url')
    expect(apiError?.message).toBe('target URL is outside the allowed scope')
    // The envelope's request_id wins over the response header.
    expect(apiError?.requestId).toBe('req-envelope')
  })

  it('falls back to the header request id and http_error for non-JSON bodies', async () => {
    stubFetch([
      { match: '/api/v1/boom', status: 500, rawText: 'upstream exploded', requestId: 'req-header-2' },
    ])
    const error: unknown = await apiFetch('/boom').catch(
      (caught: unknown) => caught,
    )
    expect(asApiError(error)?.code).toBe('http_error')
    expect(asApiError(error)?.requestId).toBe('req-header-2')
    // Clean fallback message; the raw non-JSON body is preserved in details.
    expect(asApiError(error)?.message).toBe('Request failed with status 500')
    expect(asApiError(error)?.details).toBe('upstream exploded')
  })

  it('returns undefined for 204 responses', async () => {
    stubFetch([
      { match: '/api/v1/applications/x', method: 'DELETE', status: 204 },
    ])
    await expect(
      apiFetch<void>('/applications/x', { method: 'DELETE' }),
    ).resolves.toBeUndefined()
  })

  it('returns the payload for allowed error statuses (readiness 503 degraded)', async () => {
    stubFetch([
      {
        match: '/api/v1/health/ready',
        status: 503,
        body: { status: 'degraded', checks: {} },
      },
    ])
    await expect(
      apiFetch<unknown>('/health/ready', { allowStatuses: [503] }),
    ).resolves.toEqual({ status: 'degraded', checks: {} })
  })

  it('still throws for allowed statuses carrying an error envelope', async () => {
    stubFetch([
      {
        match: '/api/v1/health/ready',
        status: 503,
        body: {
          error: {
            code: 'database_not_configured',
            message: 'no database configured',
            details: null,
            request_id: 'req-db',
          },
        },
      },
    ])
    const error: unknown = await apiFetch('/health/ready', {
      allowStatuses: [503],
    }).catch((caught: unknown) => caught)
    expect(asApiError(error)?.code).toBe('database_not_configured')
  })

  it('sends Content-Type only when there is a body', async () => {
    const { calls } = stubFetch([
      { match: '/api/v1/applications', method: 'POST', body: { id: 'x' } },
      { match: '/api/v1/health', body: { status: 'ok' } },
    ])
    await apiFetch('/applications', {
      method: 'POST',
      body: JSON.stringify({ name: 'demo' }),
    })
    await apiFetch('/health')
    const postHeaders = calls[0].init?.headers as Record<string, string>
    const getHeaders = calls[1].init?.headers as Record<string, string>
    expect(postHeaders['Content-Type']).toBe('application/json')
    expect(getHeaders['Content-Type']).toBeUndefined()
    expect(getHeaders.Accept).toBe('application/json')
  })
})

describe('asApiError', () => {
  it('passes through foreign errors as null', () => {
    expect(asApiError(new Error('plain'))).toBeNull()
    expect(asApiError('string')).toBeNull()
    expect(asApiError(null)).toBeNull()
  })
})
