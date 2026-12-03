import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { credentialsApi } from '../api/endpoints'
import type { Credential } from '../api/types'
import { formatDateTime, formatRelativeTime } from '../lib/format'
import { queryKeys } from '../lib/queryKeys'
import { ConfirmDialog } from './ConfirmDialog'
import { CredentialForm } from './CredentialForm'
import { EmptyState } from './EmptyState'
import { ErrorState } from './ErrorState'
import { LoadingState } from './LoadingState'
import { StatusBadge } from './StatusBadge'
import { useToast } from './toasts'

type FormState = { mode: 'create' } | { mode: 'edit'; credential: Credential } | null

/** Credential vault management for one application (module 2, write-only secrets). */
export function CredentialsTab({ appId }: { appId: string }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [formState, setFormState] = useState<FormState>(null)
  const [revokeTarget, setRevokeTarget] = useState<Credential | null>(null)

  const credentials = useQuery({
    queryKey: queryKeys.credentials(appId),
    queryFn: () => credentialsApi.list(appId),
    retry: false,
  })

  const revokeMutation = useMutation({
    mutationFn: (credential: Credential) =>
      credentialsApi.revoke(appId, credential.id),
    onSuccess: (_data, credential) => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      toast.notifySuccess(
        'Credential revoked',
        `${credential.label} — ciphertext kept for audit; auth profiles using it should be updated.`,
      )
      setRevokeTarget(null)
    },
    onError: (error) => toast.notifyError(error, 'Could not revoke credential'),
  })

  return (
    <div className="tab-panel">
      <div className="tab-toolbar">
        <p className="muted">
          Secrets are encrypted (Fernet) before storage and are write-only —
          the API never returns them.
        </p>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => setFormState({ mode: 'create' })}
        >
          Add credential
        </button>
      </div>

      {credentials.isError ? (
        <ErrorState
          error={credentials.error}
          onRetry={() => credentials.refetch()}
        />
      ) : credentials.isPending ? (
        <LoadingState message="Loading credentials…" />
      ) : (credentials.data?.length ?? 0) === 0 ? (
        <EmptyState
          title="No credentials stored"
          message="Add a credential so the runner (M4) can log in to this application on your behalf."
        />
      ) : (
        <div className="card table-card">
          <table className="table">
            <thead>
              <tr>
                <th>Label</th>
                <th>Username</th>
                <th>Type</th>
                <th>Created</th>
                <th>State</th>
                <th className="actions-col">Actions</th>
              </tr>
            </thead>
            <tbody>
              {credentials.data?.map((credential) => (
                <tr
                  key={credential.id}
                  className={credential.revoked_at ? 'row-muted' : undefined}
                >
                  <td>{credential.label}</td>
                  <td>
                    <code>{credential.username}</code>
                  </td>
                  <td>
                    <StatusBadge status={credential.auth_type} />
                  </td>
                  <td title={formatDateTime(credential.created_at)}>
                    {formatRelativeTime(credential.created_at)}
                  </td>
                  <td>
                    {credential.revoked_at ? (
                      <span
                        className="badge badge-neutral"
                        title={formatDateTime(credential.revoked_at)}
                      >
                        revoked {formatRelativeTime(credential.revoked_at)}
                      </span>
                    ) : (
                      <span className="badge badge-ok">active</span>
                    )}
                  </td>
                  <td className="actions-col">
                    <div className="row-actions">
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() =>
                          setFormState({ mode: 'edit', credential })
                        }
                      >
                        Edit
                      </button>
                      {!credential.revoked_at ? (
                        <button
                          type="button"
                          className="btn btn-danger-ghost btn-sm"
                          onClick={() => setRevokeTarget(credential)}
                        >
                          Revoke
                        </button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {formState ? (
        <CredentialForm
          mode={formState.mode}
          applicationId={appId}
          credential={formState.mode === 'edit' ? formState.credential : undefined}
          onClose={() => setFormState(null)}
        />
      ) : null}

      {revokeTarget ? (
        <ConfirmDialog
          title="Revoke credential?"
          message={
            <>
              <strong>{revokeTarget.label}</strong> ({revokeTarget.username})
              will stop being usable for new logins. The ciphertext is kept for
              audit; this cannot be undone from the UI.
            </>
          }
          confirmLabel="Revoke"
          onConfirm={() => revokeMutation.mutateAsync(revokeTarget)}
          onClose={() => setRevokeTarget(null)}
        />
      ) : null}
    </div>
  )
}
