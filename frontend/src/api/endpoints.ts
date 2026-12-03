/**
 * Typed endpoint functions - one module per backend resource group.
 * Mirrors `docs/API.md` (Milestone 2 surface).
 */

import { apiFetch } from './client'
import type {
  AppMap,
  Application,
  ApplicationScope,
  AuthMethod,
  AuthProfile,
  AuthType,
  ConnectivityResult,
  Credential,
  Exploration,
  GenerationTask,
  HealthResponse,
  Page,
  ReadinessResponse,
  Scenario,
  ScenarioStatus,
  TaskEnqueued,
} from './types'

// --- payloads ---

export interface ApplicationCreatePayload {
  name: string
  base_url: string
  description?: string | null
  scope?: ApplicationScope | null
}

export interface ApplicationUpdatePayload {
  name?: string
  base_url?: string
  description?: string | null
  status?: 'active' | 'paused' | 'archived'
  scope?: ApplicationScope | null
}

export interface CredentialCreatePayload {
  label: string
  username: string
  password: string
  auth_type?: AuthType
}

export interface CredentialUpdatePayload {
  label?: string
  username?: string
  /** Write-only: omit to keep the stored secret. */
  password?: string
  auth_type?: AuthType
}

export interface AuthProfileCreatePayload {
  name: string
  login_url: string
  method: AuthMethod
  config?: Record<string, unknown>
  credential_id?: string | null
}

export interface AuthProfileUpdatePayload {
  name?: string
  login_url?: string
  method?: AuthMethod
  config?: Record<string, unknown>
  credential_id?: string | null
}

// Type alias (not interface): object *types* get implicit index signatures,
// so this stays assignable to `QueryParams`.
export type ListApplicationsParams = {
  limit?: number
  offset?: number
  include_archived?: boolean
}

// --- endpoint groups ---

export const healthApi = {
  /** Liveness + service identity (never guarded, never errors). */
  get: (): Promise<HealthResponse> => apiFetch<HealthResponse>('/health'),
  /** Readiness with live dependency probes; 503 = degraded (still parsed). */
  ready: (): Promise<ReadinessResponse> =>
    apiFetch<ReadinessResponse>('/health/ready', { allowStatuses: [503] }),
}

export const applicationsApi = {
  list: (
    params: ListApplicationsParams = {},
  ): Promise<Page<Application>> =>
    apiFetch<Page<Application>>('/applications', { params }),
  get: (id: string): Promise<Application> =>
    apiFetch<Application>(`/applications/${id}`),
  create: (payload: ApplicationCreatePayload): Promise<Application> =>
    apiFetch<Application>('/applications', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  update: (
    id: string,
    payload: ApplicationUpdatePayload,
  ): Promise<Application> =>
    apiFetch<Application>(`/applications/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  /** Soft delete: archives the application (detail stays readable). */
  archive: (id: string): Promise<void> =>
    apiFetch<void>(`/applications/${id}`, { method: 'DELETE' }),
  /** Real HTTP probe from the backend machine (localhost/LAN reachable). */
  verify: (id: string): Promise<ConnectivityResult> =>
    apiFetch<ConnectivityResult>(`/applications/${id}/verify`, {
      method: 'POST',
    }),
}

export const credentialsApi = {
  list: (applicationId: string): Promise<Credential[]> =>
    apiFetch<Credential[]>(`/applications/${applicationId}/credentials`),
  create: (
    applicationId: string,
    payload: CredentialCreatePayload,
  ): Promise<Credential> =>
    apiFetch<Credential>(`/applications/${applicationId}/credentials`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  update: (
    applicationId: string,
    credentialId: string,
    payload: CredentialUpdatePayload,
  ): Promise<Credential> =>
    apiFetch<Credential>(
      `/applications/${applicationId}/credentials/${credentialId}`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  /** Revoke: stamps `revoked_at`; ciphertext is kept for audit. */
  revoke: (applicationId: string, credentialId: string): Promise<void> =>
    apiFetch<void>(
      `/applications/${applicationId}/credentials/${credentialId}`,
      { method: 'DELETE' },
    ),
}

export const authProfilesApi = {
  list: (applicationId: string): Promise<AuthProfile[]> =>
    apiFetch<AuthProfile[]>(
      `/applications/${applicationId}/auth-profiles`,
    ),
  create: (
    applicationId: string,
    payload: AuthProfileCreatePayload,
  ): Promise<AuthProfile> =>
    apiFetch<AuthProfile>(`/applications/${applicationId}/auth-profiles`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  update: (
    applicationId: string,
    profileId: string,
    payload: AuthProfileUpdatePayload,
  ): Promise<AuthProfile> =>
    apiFetch<AuthProfile>(
      `/applications/${applicationId}/auth-profiles/${profileId}`,
      { method: 'PATCH', body: JSON.stringify(payload) },
    ),
  remove: (applicationId: string, profileId: string): Promise<void> =>
    apiFetch<void>(`/applications/${applicationId}/auth-profiles/${profileId}`, {
      method: 'DELETE',
    }),
  /** Queue a verify_login task: a runner performs a real login attempt. */
  test: (applicationId: string, profileId: string): Promise<TaskEnqueued> =>
    apiFetch<TaskEnqueued>(
      `/applications/${applicationId}/auth-profiles/${profileId}/test`,
      { method: 'POST' },
    ),
}

// --- exploration (M5) ---

export interface ExplorationCreatePayload {
  start_url?: string
  max_pages?: number
  depth?: number
  max_tokens?: number
  path_filters?: string[]
  auth_profile_id?: string | null
}

// Type alias (not interface): object *types* need implicit index signatures
// to stay assignable to `QueryParams`.
export type ExplorationListParams = {
  status?: string
  limit?: number
  offset?: number
}

export interface ExplorationCreated {
  exploration: Exploration
  task_id: string
  message: string
}

export const explorationsApi = {
  list: (
    applicationId: string,
    params: ExplorationListParams = {},
  ): Promise<Page<Exploration>> =>
    apiFetch<Page<Exploration>>(
      `/applications/${applicationId}/explorations`,
      { params },
    ),
  /** Queue an AI exploration: a runner crawls, the backend synthesizes. */
  create: (
    applicationId: string,
    payload: ExplorationCreatePayload = {},
  ): Promise<ExplorationCreated> =>
    apiFetch<ExplorationCreated>(
      `/applications/${applicationId}/explorations`,
      { method: 'POST', body: JSON.stringify(payload) },
    ),
  get: (explorationId: string): Promise<Exploration> =>
    apiFetch<Exploration>(`/explorations/${explorationId}`),
  appMap: (explorationId: string): Promise<AppMap> =>
    apiFetch<AppMap>(`/explorations/${explorationId}/app-map`),
  cancel: (explorationId: string): Promise<Exploration> =>
    apiFetch<Exploration>(`/explorations/${explorationId}/cancel`, {
      method: 'POST',
    }),
}

// --- scenarios (M5) ---

export type ScenarioListParams = {
  status?: ScenarioStatus
  category?: string
  selected?: boolean
  exploration_id?: string
  limit?: number
  offset?: number
}

export interface ScenarioGeneratePayload {
  exploration_id: string
  category?: string
}

export interface ScenarioUpdatePayload {
  title?: string
  category?: string
  priority?: string
  status?: ScenarioStatus
  selected?: boolean
  rationale?: string | null
  steps?: Array<Record<string, unknown>>
}

export interface ScenarioSelectionResult {
  selected: number
  deselected: number
  scenarios: Scenario[]
}

export const scenariosApi = {
  list: (
    applicationId: string,
    params: ScenarioListParams = {},
  ): Promise<Page<Scenario>> =>
    apiFetch<Page<Scenario>>(`/applications/${applicationId}/scenarios`, {
      params,
    }),
  get: (scenarioId: string): Promise<Scenario> =>
    apiFetch<Scenario>(`/scenarios/${scenarioId}`),
  /** Queue AI generation from a completed exploration. */
  generate: (
    applicationId: string,
    payload: ScenarioGeneratePayload,
  ): Promise<TaskEnqueued> =>
    apiFetch<TaskEnqueued>(`/applications/${applicationId}/scenarios/generate`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  update: (
    scenarioId: string,
    payload: ScenarioUpdatePayload,
  ): Promise<Scenario> =>
    apiFetch<Scenario>(`/scenarios/${scenarioId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  approve: (scenarioId: string): Promise<Scenario> =>
    apiFetch<Scenario>(`/scenarios/${scenarioId}/approve`, { method: 'POST' }),
  reject: (scenarioId: string): Promise<Scenario> =>
    apiFetch<Scenario>(`/scenarios/${scenarioId}/reject`, { method: 'POST' }),
  /** Archive (soft delete). */
  remove: (scenarioId: string): Promise<Scenario> =>
    apiFetch<Scenario>(`/scenarios/${scenarioId}`, { method: 'DELETE' }),
  /** Bulk-select scenarios for the next run (deselects the rest). */
  select: (
    applicationId: string,
    scenarioIds: string[],
  ): Promise<ScenarioSelectionResult> =>
    apiFetch<ScenarioSelectionResult>(
      `/applications/${applicationId}/scenarios/select`,
      { method: 'POST', body: JSON.stringify({ scenario_ids: scenarioIds }) },
    ),
  generationTask: (taskId: string): Promise<GenerationTask> =>
    apiFetch<GenerationTask>(`/scenarios/tasks/${taskId}`),
  cancelGenerationTask: (taskId: string): Promise<{ task_id: string; status: string }> =>
    apiFetch<{ task_id: string; status: string }>(
      `/scenarios/tasks/${taskId}/cancel`,
      { method: 'POST' },
    ),
}
