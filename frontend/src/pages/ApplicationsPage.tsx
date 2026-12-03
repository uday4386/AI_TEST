import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { applicationsApi } from '../api/endpoints'
import { ApplicationForm } from '../components/ApplicationForm'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { EmptyState } from '../components/EmptyState'
import { ErrorState } from '../components/ErrorState'
import { LoadingState } from '../components/LoadingState'
import { PageHeader } from '../components/PageHeader'
import { Pagination } from '../components/Pagination'
import { StatusBadge, VerificationBadge } from '../components/StatusBadge'
import { useToast } from '../components/toasts'
import { formatLatency, formatRelativeTime, truncateMiddle } from '../lib/format'
import { queryKeys } from '../lib/queryKeys'
import type { Application } from '../api/types'

const PAGE_SIZE = 20

type FormState = { mode: 'create' } | { mode: 'edit'; app: Application } | null

export function ApplicationsPage() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [page, setPage] = useState(0)
  const [includeArchived, setIncludeArchived] = useState(false)
  const [search, setSearch] = useState('')
  const [formState, setFormState] = useState<FormState>(null)
  const [archiveTarget, setArchiveTarget] = useState<Application | null>(null)

  const listParams = useMemo(
    () => ({
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
      include_archived: includeArchived,
    }),
    [page, includeArchived],
  )

  const applications = useQuery({
    queryKey: queryKeys.applicationList(listParams),
    queryFn: () => applicationsApi.list(listParams),
    placeholderData: keepPreviousData,
    retry: false,
  })

  const verifyMutation = useMutation({
    mutationFn: (id: string) => applicationsApi.verify(id),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      const summary = `${result.status_code ?? '—'} · ${formatLatency(result.latency_ms)} · ${result.url}`
      const detail = result.error ? `${summary} — ${result.error}` : summary
      if (result.reachable) {
        toast.notifySuccess('Verification succeeded', detail)
      } else {
        toast.pushToast({
          kind: 'error',
          title: 'Target unreachable',
          message: detail,
        })
      }
    },
    onError: (error) => toast.notifyError(error, 'Verification failed'),
  })

  const archiveMutation = useMutation({
    mutationFn: (id: string) => applicationsApi.archive(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['applications'] })
      toast.notifySuccess(
        'Application archived',
        'Hidden from the default list; credentials stay encrypted for audit.',
      )
      setArchiveTarget(null)
    },
    onError: (error) => toast.notifyError(error, 'Could not archive application'),
  })

  const filtered = useMemo(() => {
    const items = applications.data?.items ?? []
    const query = search.trim().toLowerCase()
    if (!query) {
      return items
    }
    return items.filter((app) =>
      [app.name, app.base_url, app.description ?? ''].some((value) =>
        value.toLowerCase().includes(query),
      ),
    )
  }, [applications.data, search])

  return (
    <div className="page">
      <PageHeader
        title="Applications"
        description="Register web applications under test, verify connectivity, and manage credentials and login strategies."
        actions={
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => setFormState({ mode: 'create' })}
          >
            Register application
          </button>
        }
      />

      <div className="toolbar">
        <input
          type="search"
          className="input toolbar-search"
          placeholder="Filter by name, URL or description…"
          aria-label="Filter applications"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value)
            setPage(0)
          }}
        />
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={includeArchived}
            onChange={(event) => {
              setIncludeArchived(event.target.checked)
              setPage(0)
            }}
          />
          Include archived
        </label>
      </div>

      {applications.isError ? (
        <ErrorState
          error={applications.error}
          onRetry={() => applications.refetch()}
        />
      ) : applications.isPending ? (
        <LoadingState message="Loading applications…" />
      ) : filtered.length === 0 ? (
        search.trim() ? (
          <EmptyState
            title="No matches"
            message={`Nothing matches “${search.trim()}” on this page.`}
          />
        ) : (
          <EmptyState
            title="No applications yet"
            message="Register your first application under test — any localhost, private-network or authorised dev-site URL works."
            action={
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => setFormState({ mode: 'create' })}
              >
                Register application
              </button>
            }
          />
        )
      ) : (
        <>
          <div className="card table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Base URL</th>
                  <th>Status</th>
                  <th>Connectivity</th>
                  <th>Last verified</th>
                  <th className="actions-col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((app) => {
                  const verifying =
                    verifyMutation.isPending && verifyMutation.variables === app.id
                  return (
                    <tr
                      key={app.id}
                      className={app.status === 'archived' ? 'row-muted' : undefined}
                    >
                      <td>
                        <Link to={`/applications/${app.id}`} className="row-link">
                          {app.name}
                        </Link>
                        {app.description ? (
                          <p className="cell-sub">{truncateMiddle(app.description, 64)}</p>
                        ) : null}
                      </td>
                      <td>
                        <code title={app.base_url}>
                          {truncateMiddle(app.base_url)}
                        </code>
                      </td>
                      <td>
                        <StatusBadge status={app.status} />
                      </td>
                      <td>
                        <VerificationBadge result={app.last_verification} showDetail />
                      </td>
                      <td>{formatRelativeTime(app.last_verified_at)}</td>
                      <td className="actions-col">
                        <div className="row-actions">
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={verifying}
                            onClick={() => verifyMutation.mutate(app.id)}
                          >
                            {verifying ? 'Probing…' : 'Verify'}
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() => setFormState({ mode: 'edit', app })}
                          >
                            Edit
                          </button>
                          {app.status !== 'archived' ? (
                            <button
                              type="button"
                              className="btn btn-danger-ghost btn-sm"
                              onClick={() => setArchiveTarget(app)}
                            >
                              Archive
                            </button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <Pagination
            page={page}
            pageSize={PAGE_SIZE}
            total={applications.data?.total ?? 0}
            onPageChange={setPage}
          />
        </>
      )}

      {formState ? (
        <ApplicationForm
          app={formState.mode === 'edit' ? formState.app : undefined}
          onClose={() => setFormState(null)}
        />
      ) : null}

      {archiveTarget ? (
        <ConfirmDialog
          title="Archive application?"
          message={
            <>
              <strong>{archiveTarget.name}</strong> will be hidden from the
              default list. Stored credentials stay encrypted for audit, and
              the application can be restored from its detail page.
            </>
          }
          confirmLabel="Archive"
          onConfirm={() => archiveMutation.mutateAsync(archiveTarget.id)}
          onClose={() => setArchiveTarget(null)}
        />
      ) : null}
    </div>
  )
}
