/**
 * Central TanStack Query keys. Everything application-scoped lives under
 * the `['applications']` prefix so one invalidation refreshes list, detail,
 * credentials and auth profiles together.
 */

export const queryKeys = {
  health: ['health'] as const,
  readiness: ['health', 'ready'] as const,
  applications: ['applications'] as const,
  applicationList: (params: Record<string, unknown>) =>
    ['applications', 'list', params] as const,
  application: (id: string) => ['applications', 'detail', id] as const,
  credentials: (applicationId: string) =>
    ['applications', 'detail', applicationId, 'credentials'] as const,
  authProfiles: (applicationId: string) =>
    ['applications', 'detail', applicationId, 'auth-profiles'] as const,
  explorations: (applicationId: string) =>
    ['applications', 'detail', applicationId, 'explorations'] as const,
  exploration: (explorationId: string) =>
    ['explorations', 'detail', explorationId] as const,
  appMap: (explorationId: string) =>
    ['explorations', 'app-map', explorationId] as const,
  scenarios: (applicationId: string) =>
    ['applications', 'detail', applicationId, 'scenarios'] as const,
  generationTask: (taskId: string) => ['generation-tasks', taskId] as const,
}
