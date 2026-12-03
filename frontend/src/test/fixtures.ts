/** API payload fixtures shared by the tests. */

import type {
  AppMap,
  Application,
  AuthProfile,
  Credential,
  Exploration,
  GenerationTask,
  HealthResponse,
  ReadinessResponse,
  Scenario,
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

export function makeExploration(overrides: Partial<Exploration> = {}): Exploration {
  return {
    id: 'eeeeeeea-0000-4000-8000-000000000001',
    application_id: '3f9a2c1e-1111-4000-8000-000000000001',
    status: 'completed',
    ai_model: 'anthropic/claude-3.5-sonnet',
    config: {
      start_url: 'http://127.0.0.1:9000/',
      max_pages: 25,
      depth: 3,
      max_tokens: 200000,
    },
    stats: {
      pages: 2,
      features: 3,
      tokens: { prompt_tokens: 1200, completion_tokens: 800, total_tokens: 2000 },
      errors: [],
    },
    started_at: '2026-12-03T12:00:00Z',
    finished_at: '2026-12-03T12:02:00Z',
    task_id: 'task-1',
    ...overrides,
  }
}

export function makeAppMap(overrides: Partial<AppMap> = {}): AppMap {
  return {
    exploration_id: 'eeeeeeea-0000-4000-8000-000000000001',
    status: 'completed',
    pages: [
      {
        id: 'page-1',
        url: 'http://127.0.0.1:9000/',
        title: 'Sign in',
        discovered_from_id: null,
        dom_snapshot_path: 'task-1/snap1.json',
      },
      {
        id: 'page-2',
        url: 'http://127.0.0.1:9000/dashboard',
        title: 'Dashboard',
        discovered_from_id: 'page-1',
        dom_snapshot_path: 'task-1/snap2.json',
      },
    ],
    features: [
      {
        id: 'feat-1',
        page_id: 'page-1',
        name: 'login form',
        kind: 'form',
        location: { selector: '#login-submit' },
        description: 'Submits credentials',
      },
      {
        id: 'feat-2',
        page_id: 'page-2',
        name: 'sign out',
        kind: 'button',
        location: { selector: '#logout' },
        description: null,
      },
    ],
    ...overrides,
  }
}

export function makeScenario(overrides: Partial<Scenario> = {}): Scenario {
  return {
    id: 'scen0000-0000-4000-8000-000000000001',
    application_id: '3f9a2c1e-1111-4000-8000-000000000001',
    exploration_id: 'eeeeeeea-0000-4000-8000-000000000001',
    feature_id: null,
    title: 'Login with valid credentials',
    category: 'smoke',
    priority: 'P0',
    status: 'draft',
    selected: false,
    steps: [
      { action: 'goto', url: 'http://127.0.0.1:9000/' },
      { action: 'fill', selector: '#username', value: '<CREDENTIAL>' },
      { action: 'click', selector: '#login-submit' },
      { action: 'expect_url', pattern: 'http://127.0.0.1:9000/' },
    ],
    rationale: 'Core happy path.',
    created_at: '2026-12-03T12:05:00Z',
    updated_at: '2026-12-03T12:05:00Z',
    ...overrides,
  }
}

export function makeGenerationTask(
  overrides: Partial<GenerationTask> = {},
): GenerationTask {
  return {
    task_id: 'gen-task-1',
    kind: 'generate_scenarios',
    status: 'pending',
    summary: null,
    error: null,
    created_at: '2026-12-03T12:05:00Z',
    started_at: null,
    finished_at: null,
    ...overrides,
  }
}
