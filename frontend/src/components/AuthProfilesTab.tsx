import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { authProfilesApi, credentialsApi } from '../api/endpoints'
import type { AuthProfile } from '../api/types'
import { formatRelativeTime, truncateMiddle } from '../lib/format'
import { queryKeys } from '../lib/queryKeys'
import { AuthProfileForm } from './AuthProfileForm'
import { ConfirmDialog } from './ConfirmDialog'
import { EmptyState } from './EmptyState'
import { ErrorState } from './ErrorState'
import { LoadingState } from './LoadingState'
import { StatusBadge } from './StatusBadge'
import { useToast } from './toasts'

type FormState = { mode: 'create' } | { mode: 'edit'; profile: AuthProfile } | null

/** Login strategies for one application; bound to vault credentials. */
export function AuthProfilesTab({ appId }: { appId: string }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [formState, setFormState] = useState<FormState>(null)
  const [deleteTarget, setDeleteTarget] = useState<AuthProfile | null>(null)

  const profiles = useQuery({
    queryKey: queryKeys.authProfiles(appId),
    queryFn: () => authProfilesApi.list(appId),
    retry: false,
  })
  // Shared cache key with CredentialsTab: also used for the binding select.
  const credentials = useQuery({
    queryKey: queryKeys.credentials(appId),
    queryFn: () => credentialsApi.list(appId),
    retry: false,
  })

  const deleteMutation = useMutation({
    mutationFn: (profile: AuthProfile) =>
      authProfilesApi.remove(appId, profile.id),
    onSuccess: (_data, profile) => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      toast.notifySuccess('Auth profile deleted', profile.name)
      setDeleteTarget(null)
    },
    onError: (error) => toast.notifyError(error, 'Could not delete auth profile'),
  })

  // M4: hand the profile to a running runner for a real login attempt.
  const testMutation = useMutation({
    mutationFn: (profile: AuthProfile) => authProfilesApi.test(appId, profile.id),
    onSuccess: (task, profile) => {
      toast.notifySuccess(
        'Login verification queued',
        `${profile.name}: task ${task.task_id.slice(0, 8)}… - a running runner will attempt the login and attach a screenshot.`,
      )
    },
    onError: (error) =>
      toast.notifyError(error, 'Could not queue login verification'),
  })

  function credentialLabel(profile: AuthProfile): string {
    if (!profile.credential_id) {
      return '—'
    }
    const match = credentials.data?.find(
      (credential) => credential.id === profile.credential_id,
    )
    return match ? `${match.label} (${match.username})` : 'unknown credential'
  }

  return (
    <div className="tab-panel">
      <div className="tab-toolbar">
        <p className="muted">
          How the runner authenticates. Config is method-specific JSON — for
          form login, typically selectors and success criteria. “Test login”
          queues a real verification attempt on any running runner.
        </p>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => setFormState({ mode: 'create' })}
        >
          Add auth profile
        </button>
      </div>

      {profiles.isError ? (
        <ErrorState
          error={profiles.error}
          onRetry={() => profiles.refetch()}
        />
      ) : profiles.isPending ? (
        <LoadingState message="Loading auth profiles…" />
      ) : (profiles.data?.length ?? 0) === 0 ? (
        <EmptyState
          title="No auth profiles"
          message="Describe how to log in (URL, method, selectors) so generated scenarios can authenticate."
        />
      ) : (
        <div className="card table-card">
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Method</th>
                <th>Login URL</th>
                <th>Credential</th>
                <th>Config</th>
                <th className="actions-col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {profiles.data?.map((profile) => (
                <tr key={profile.id}>
                  <td>
                    {profile.name}
                    <p className="cell-sub">
                      updated {formatRelativeTime(profile.updated_at)}
                    </p>
                  </td>
                  <td>
                    <StatusBadge status={profile.method} />
                  </td>
                  <td>
                    <code title={profile.login_url}>
                      {truncateMiddle(profile.login_url, 40)}
                    </code>
                  </td>
                  <td>{credentialLabel(profile)}</td>
                  <td>
                    <code
                      className="config-cell"
                      title={JSON.stringify(profile.config, null, 2)}
                    >
                      {truncateMiddle(JSON.stringify(profile.config), 32)}
                    </code>
                  </td>
                  <td className="actions-col">
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={testMutation.isPending}
                        title="Queue a verify_login task for a runner"
                        onClick={() => testMutation.mutate(profile)}
                      >
                        {testMutation.isPending ? 'Testing…' : 'Test login'}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => setFormState({ mode: 'edit', profile })}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger-ghost btn-sm"
                        onClick={() => setDeleteTarget(profile)}
                      >
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {formState ? (
        <AuthProfileForm
          applicationId={appId}
          profile={formState.mode === 'edit' ? formState.profile : undefined}
          credentials={credentials.data ?? []}
          onClose={() => setFormState(null)}
        />
      ) : null}

      {deleteTarget ? (
        <ConfirmDialog
          title="Delete auth profile?"
          message={
            <>
              <strong>{deleteTarget.name}</strong> will be permanently removed.
              Stored credentials are not affected.
            </>
          }
          confirmLabel="Delete"
          onConfirm={() => deleteMutation.mutateAsync(deleteTarget)}
          onClose={() => setDeleteTarget(null)}
        />
      ) : null}
    </div>
  )
}
