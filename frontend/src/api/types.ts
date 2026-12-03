/**
 * TypeScript mirrors of the backend Pydantic schemas
 * (`backend/app/schemas/*`). Keep in sync when the API contract changes.
 */

// --- shared ---

/** Pagination envelope returned by collection endpoints (`docs/API.md`). */
export interface Page<T> {
  items: T[]
  total: number
}

// --- applications (module 1) ---

export type ApplicationStatus = 'active' | 'paused' | 'archived'

export interface ApplicationScope {
  allowed_hosts?: string[]
  path_prefixes?: string[]
}

export interface Application {
  id: string
  name: string
  base_url: string
  description: string | null
  status: string
  scope: ApplicationScope | null
  /** Last persisted connectivity probe result (shape of `ConnectivityResult`). */
  last_verification: ConnectivityResult | null
  last_verified_at: string | null
  created_at: string
  updated_at: string
}

export interface ConnectivityResult {
  url: string
  reachable: boolean
  status_code: number | null
  latency_ms: number | null
  error: string | null
  checked_at: string
}

// --- credentials (module 2 vault; secrets are write-only) ---

export type AuthType = 'password' | 'basic' | 'token'

export interface Credential {
  id: string
  application_id: string
  label: string
  username: string
  auth_type: string
  created_at: string
  updated_at: string
  revoked_at: string | null
}

// --- auth profiles (module 2 login strategies) ---

export type AuthMethod = 'form' | 'basic' | 'token'

export interface AuthProfile {
  id: string
  application_id: string
  credential_id: string | null
  name: string
  login_url: string
  method: string
  config: Record<string, unknown>
  created_at: string
  updated_at: string
}

// --- runner protocol (M4) ---

/** Response of POST .../auth-profiles/{pid}/test - work queued for a runner. */
export interface TaskEnqueued {
  task_id: string
  kind: string
  status: string
  message: string
}

// --- exploration (M5) ---

export type ExplorationStatus =
  | 'queued'
  | 'running'
  | 'completed'
  | 'failed'
  | 'cancelled'

export interface ExplorationStats {
  pages?: number
  features?: number
  tokens?: { prompt_tokens?: number; completion_tokens?: number; total_tokens?: number }
  errors?: string[]
  error?: string
  [key: string]: unknown
}

export interface ExplorationConfig {
  start_url?: string
  max_pages?: number
  depth?: number
  max_tokens?: number
  path_filters?: string[]
  auth_profile_id?: string | null
  task_id?: string
}

export interface Exploration {
  id: string
  application_id: string
  status: ExplorationStatus
  ai_model: string | null
  config: ExplorationConfig | null
  stats: ExplorationStats | null
  started_at: string | null
  finished_at: string | null
  task_id: string | null
}

export interface ExplorationPage {
  id: string
  url: string
  title: string | null
  discovered_from_id: string | null
  dom_snapshot_path: string | null
}

export interface ExplorationFeature {
  id: string
  page_id: string | null
  name: string
  kind: string
  location: Record<string, unknown> | null
  description: string | null
}

export interface AppMap {
  exploration_id: string
  status: ExplorationStatus
  pages: ExplorationPage[]
  features: ExplorationFeature[]
}

// --- scenarios (M5) ---

export type ScenarioCategory =
  | 'smoke'
  | 'navigation'
  | 'form_validation'
  | 'edge_case'
  | 'regression'

export type ScenarioPriority = 'P0' | 'P1' | 'P2' | 'P3'
export type ScenarioStatus = 'draft' | 'approved' | 'rejected' | 'archived'

export interface ScenarioStep {
  action: string
  [key: string]: unknown
}

export interface Scenario {
  id: string
  application_id: string
  exploration_id: string | null
  feature_id: string | null
  title: string
  category: ScenarioCategory
  priority: ScenarioPriority
  status: ScenarioStatus
  selected: boolean
  steps: ScenarioStep[]
  rationale: string | null
  created_at: string
  updated_at: string
}

export interface ScenarioGenerationResult {
  created: Scenario[]
  quarantined: Array<Record<string, unknown>>
  usage: Record<string, number>
  model: string
  prompt_version: string
}

export interface GenerationTask {
  task_id: string
  kind: string
  status: string
  summary: Record<string, unknown> | null
  error: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

// --- health ---

export interface AppInfo {
  name: string
  version: string
  environment: string
}

export interface HealthResponse {
  status: 'ok'
  app: AppInfo
  timestamp: string
  uptime_seconds: number
}

export type DependencyStatus = 'ok' | 'error' | 'configured' | 'not_configured'

export interface DependencyCheck {
  status: DependencyStatus
  detail: string | null
}

export interface ReadinessResponse {
  status: 'ok' | 'degraded'
  checks: Record<string, DependencyCheck>
}
