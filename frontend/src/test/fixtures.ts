/** API payload fixtures shared by the tests. */

import type {
  Application,
  AuthProfile,
  Credential,
  HealthResponse,
  ReadinessResponse,
} from '../api/types'

export function makeApplication(
  overrides: Partial<Application> = {},
): Application {
  return {
    id: '3f9a2c1e-1111-4000-8000-000000000001',
    name: 'Acme Demo (target)',
    base_url: 'http://127.0.0.1:9000',
    description: 'Static demo target for sandbox testing',
    status: 'active',
    scope: { allowed_hosts: ['127.0.0.1'], path_prefixes: [] },
    last_verification: {
      url: 'http://127.0.0.1:9000',
      reachable: true,
      status_code: 307,
      latency_ms: 27.6,
      error: null,
      checked_at: '2026-12-03T11:21:37Z',
    },
    last_verified_at: '2026-12-03T11:21:37Z',
    created_at: '2026-12-01T10:00:00Z',
    updated_at: '2026-12-02T10:00:00Z',
    ...overrides,
  }
}

export function makeCredential(overrides: Partial<Credential> = {}): Credential {
  return {
    id: 'aaaaaaab-0000-4000-8000-000000000001',
    application_id: '3f9a2c1e-1111-4000-8000-000000000001',
    label: 'demo user',
    username: 'demo@acme.local',
    auth_type: 'password',
    created_at: '2026-12-01T10:05:00Z',
    updated_at: '2026-12-01T10:05:00Z',
    revoked_at: null,
    ...overrides,
  }
}

export function makeAuthProfile(
  overrides: Partial<AuthProfile> = {},
): AuthProfile {
  return {
    id:
      'cccccccd-0000-4000-8000-000000000001',
    application_id: '3f9a2c1e-1111-4000-8000-000000000001',
    credential_id: 'aaaaaaab-0000-4000-8000-000000000001',
    name: 'acme login',
    login_url: 'http://127.0.0.1:9000/login',
    method: 'form',
    config: { username_selector: '#username' },
    created_at: '2026-12-01T10:10:00Z',
    updated_at: '2026-12-01T10:10:00Z',
    ...overrides,
  }
}

export function makeReadiness(
  overrides: Partial<ReadinessResponse> = {},
): ReadinessResponse {
  return {
    status: 'ok',
    checks: {
      database: { status: 'ok', detail: null },
      credential_vault: { status: 'configured', detail: null },
      ai_provider: {
        status: 'not_configured',
        detail: 'no AI provider key set (explorer arrives in M5)',
      },
      runner_auth: { status: 'configured', detail: null },
    },
    ...overrides,
  }
}

export function makeHealth(): HealthResponse {
  return {
    status: 'ok',
    app: {
      name: 'ai-testing-platform-backend',
      version: '0.1.0',
      environment: 'development',
    },
    timestamp: '2026-12-03T12:00:00Z',
    uptime_seconds: 125,
  }
}

/** Backend error envelope (docs/API.md). */
export function errorEnvelope(
  code: string,
  message: string,
  requestId: string | null,
): unknown {
  return {
    error: { code, message, details: null, request_id: requestId },
  }
}
