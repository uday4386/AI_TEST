/**
 * Typed endpoint functions - one module per backend resource group.
 * Mirrors `docs/API.md` (Milestone 2 surface).
 */

import { apiFetch } from './client'
import type {
  Application,
  ApplicationScope,
  AuthMethod,
  AuthProfile,
  AuthType,
  ConnectivityResult,
  Credential,
  HealthResponse,
  Page,
  ReadinessResponse,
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
