import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { asApiError } from '../api/client'
import { applicationsApi } from '../api/endpoints'
import { ApplicationForm } from '../components/ApplicationForm'
import { AuthProfilesTab } from '../components/AuthProfilesTab'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { CredentialsTab } from '../components/CredentialsTab'
import { ErrorState } from '../components/ErrorState'
import { ExplorationsTab } from '../components/ExplorationsTab'
import { LoadingState } from '../components/LoadingState'
import { ScenariosTab } from '../components/ScenariosTab'
import { StatusBadge, VerificationBadge } from '../components/StatusBadge'
import { useToast } from '../components/toasts'
import {
  formatDateTime,
  formatLatency,
  formatRelativeTime,
} from '../lib/format'
import { queryKeys } from '../lib/queryKeys'

type DetailTab = 'credentials' | 'profiles' | 'explorations' | 'scenarios'

/** Application workspace: overview + connectivity + credentials + auth profiles + AI explorer + scenarios. */
export function ApplicationDetailPage() {
  const { id = '' } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [tab, setTab] = useState<DetailTab>('credentials')
  const [editOpen, setEditOpen] = useState(false)
  const [archiveOpen, setArchiveOpen] = useState(false)

  const appQuery = useQuery({
    queryKey: queryKeys.application(id),
    queryFn: () => applicationsApi.get(id),
    retry: false,
    enabled: Boolean(id),
  })

  const verifyMutation = useMutation({
    mutationFn: () => applicationsApi.verify(id),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      const summary = `${result.status_code ?? '—'} · ${formatLatency(result.latency_ms)} · ${result.url}`
      if (result.reachable) {
        toast.notifySuccess('Verification succeeded', summary)
      } else {
        toast.pushToast({
          kind: 'error',
          title: 'Target unreachable',
          message: result.error ? `${summary} — ${result.error}` : summary,
        })
      }
    },
    onError: (error) => toast.notifyError(error, 'Verification failed'),
  })

  const archiveMutation = useMutation({
    mutationFn: () => applicationsApi.archive(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      toast.notifySuccess('Application archived')
      navigate('/applications')
    },
    onError: (error) => toast.notifyError(error, 'Could not archive application'),
  })

  const restoreMutation = useMutation({
    mutationFn: () => applicationsApi.update(id, { status: 'active' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      toast.notifySuccess('Application restored')
    },
    onError: (error) => toast.notifyError(error, 'Could not restore application'),
  })

  if (appQuery.isPending) {
    return (
      <div className="page">
        <LoadingState message="Loading application…" />
      </div>
    )
  }

  if (appQuery.isError || !appQuery.data) {
    const notFound = asApiError(appQuery.error)?.code === 'not_found'
    return (
      <div className="page">
        <Link className="back-link" to="/applications">
          ← Applications
        </Link>
        <ErrorState
          error={appQuery.error}
          title={notFound ? 'Application not found' : undefined}
          onRetry={notFound ? undefined : () => appQuery.refetch()}
        />
      </div>
    )
  }

  const app = appQuery.data
  const verification = app.last_verification
  const allowedHosts = app.scope?.allowed_hosts ?? []

  return (
    <div className="page">
      <Link className="back-link" to="/applications">
        ← Applications
      </Link>

      <header className="detail-header">
        <div>
          <div className="detail-title-row">
            <h1>{app.name}</h1>
            <StatusBadge status={app.status} />
          </div>
          <p className="detail-url">
            <code>{app.base_url}</code>
          </p>
          {app.description ? <p className="muted">{app.description}</p> : null}
        </div>
        <div className="page-actions">
          <button
            type="button"
            className="btn btn-primary"
            disabled={verifyMutation.isPending}
            onClick={() => verifyMutation.mutate()}
          >
            {verifyMutation.isPending ? 'Probing…' : 'Verify now'}
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => setEditOpen(true)}
          >
            Edit
          </button>
          {app.status === 'archived' ? (
            <button
              type="button"
              className="btn btn-secondary"
              disabled={restoreMutation.isPending}
              onClick={() => restoreMutation.mutate()}
            >
              Restore
            </button>
          ) : (
            <button
              type="button"
              className="btn btn-danger-ghost"
              onClick={() => setArchiveOpen(true)}
            >
              Archive
            </button>
          )}
        </div>
      </header>

      <div className="detail-grid">
        <section className="card">
          <h2 className="card-title">Connectivity</h2>
          <p className="verification-row">
            <VerificationBadge result={verification} showDetail />
          </p>
          {verification && !verification.reachable && verification.error ? (
            <p className="field-error">{verification.error}</p>
          ) : null}
          {verification ? (
            <p className="muted">
              Last checked {formatDateTime(verification.checked_at)} (
              {formatRelativeTime(verification.checked_at)}) against{' '}
              <code>{verification.url}</code>
            </p>
          ) : (
            <p className="muted">
              Never verified — run a probe to check this machine can reach the
              target (localhost/LAN included).
            </p>
          )}
          <p className="field-hint">
            The probe runs <strong>from the machine hosting the backend</strong>
            , so the target must be reachable from there — firewalled or
            offline networks report unreachable even when the URL itself is
            valid.
          </p>
        </section>

        <section className="card">
          <h2 className="card-title">Overview</h2>
          <dl className="kv-grid">
            <div>
              <dt>Scope</dt>
              <dd>
                {allowedHosts.length > 0 ? (
                  allowedHosts.map((host) => (
                    <code className="chip" key={host}>
                      {host}
                    </code>
                  ))
                ) : (
                  <span className="muted">auto-derived from base URL</span>
                )}
              </dd>
            </div>
            <div>
              <dt>Created</dt>
              <dd>{formatDateTime(app.created_at)}</dd>
            </div>
            <div>
              <dt>Updated</dt>
              <dd>{formatDateTime(app.updated_at)}</dd>
            </div>
            <div>
              <dt>Last verified</dt>
              <dd>{formatRelativeTime(app.last_verified_at)}</dd>
            </div>
          </dl>
        </section>
      </div>

      <div className="tabs" role="tablist" aria-label="Application sections">
        {(
          [
            ['credentials', 'Credentials'],
            ['profiles', 'Auth profiles'],
            ['explorations', 'Explorations'],
            ['scenarios', 'Scenarios'],
          ] as Array<[DetailTab, string]>
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={tab === value}
            className={tab === value ? 'tab active' : 'tab'}
            onClick={() => setTab(value)}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'credentials' ? (
        <CredentialsTab appId={id} />
      ) : tab === 'profiles' ? (
        <AuthProfilesTab appId={id} />
      ) : tab === 'explorations' ? (
        <ExplorationsTab appId={id} />
      ) : (
        <ScenariosTab appId={id} />
      )}

      {editOpen ? (
        <ApplicationForm app={app} onClose={() => setEditOpen(false)} />
      ) : null}

      {archiveOpen ? (
        <ConfirmDialog
          title="Archive application?"
          message={
            <>
              <strong>{app.name}</strong> will be hidden from the default list.
              Credentials stay encrypted for audit; restore it any time from
              this page.
            </>
          }
          confirmLabel="Archive"
          onConfirm={() => archiveMutation.mutateAsync()}
          onClose={() => setArchiveOpen(false)}
        />
      ) : null}
    </div>
  )
}
