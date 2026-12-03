import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { asApiError } from '../api/client'
import { explorationsApi } from '../api/endpoints'
import type { Exploration } from '../api/types'
import { formatDateTime, formatRelativeTime } from '../lib/format'
import { queryKeys } from '../lib/queryKeys'
import { ConfirmDialog } from './ConfirmDialog'
import { EmptyState } from './EmptyState'
import { ErrorState } from './ErrorState'
import { LoadingState } from './LoadingState'
import { StatusBadge } from './StatusBadge'
import { useToast } from './toasts'

const ACTIVE_STATUSES = new Set(['queued', 'running'])

/** AI explorations for one application: start, watch progress, cancel. */
export function ExplorationsTab({ appId }: { appId: string }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [startOpen, setStartOpen] = useState(false)
  const [cancelTarget, setCancelTarget] = useState<Exploration | null>(null)
  const [maxPages, setMaxPages] = useState('25')
  const [depth, setDepth] = useState('3')
  const [maxTokens, setMaxTokens] = useState('200000')

  const explorations = useQuery({
    queryKey: queryKeys.explorations(appId),
    queryFn: () => explorationsApi.list(appId),
    retry: false,
    // poll while anything is still in flight (SSE lands in M5 polish)
    refetchInterval: (query) =>
      (query.state.data?.items ?? []).some((item) =>
        ACTIVE_STATUSES.has(item.status),
      )
        ? 3000
        : false,
  })

  const startMutation = useMutation({
    mutationFn: () =>
      explorationsApi.create(appId, {
        max_pages: Number(maxPages) || undefined,
        depth: Number(depth) || undefined,
        max_tokens: Number(maxTokens) || undefined,
      }),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.explorations(appId) })
      setStartOpen(false)
      toast.notifySuccess(
        'Exploration queued',
        `Task ${result.task_id.slice(0, 8)}… — a running runner will crawl the app.`,
      )
    },
    onError: (error) => {
      const apiError = asApiError(error)
      toast.notifyError(
        error,
        apiError?.code === 'invalid_exploration_config'
          ? 'Invalid exploration config'
          : undefined,
      )
    },
  })

  const cancelMutation = useMutation({
    mutationFn: (exploration: Exploration) =>
      explorationsApi.cancel(exploration.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.explorations(appId) })
      toast.notifySuccess('Exploration cancelled')
      setCancelTarget(null)
    },
    onError: (error) => toast.notifyError(error, 'Could not cancel exploration'),
  })

  const items = explorations.data?.items ?? []

  return (
    <div className="tab-panel">
      <div className="tab-toolbar">
        <p className="muted">
          Autonomous crawls of the application. A runner visits pages within
          scope and uploads DOM snapshots (never input values); the backend
          analyses them with the configured AI model into an app map.
        </p>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          onClick={() => setStartOpen(true)}
        >
          Start exploration
        </button>
      </div>

      {explorations.isError ? (
        <ErrorState
          error={explorations.error}
          onRetry={() => explorations.refetch()}
        />
      ) : explorations.isPending ? (
        <LoadingState message="Loading explorations…" />
      ) : items.length === 0 ? (
        <EmptyState
          title="No explorations yet"
          message="Start one to build the app map (pages + features) that scenario generation consumes."
        />
      ) : (
        <div className="card table-card">
          <table className="table">
            <thead>
              <tr>
                <th>Status</th>
                <th>Started</th>
                <th>Pages</th>
                <th>Features</th>
                <th>Tokens</th>
                <th>AI model</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {items.map((exploration) => {
                const stats = exploration.stats ?? {}
                const tokens = stats.tokens?.total_tokens ?? 0
                return (
                  <tr key={exploration.id}>
                    <td>
                      <StatusBadge status={exploration.status} />
                    </td>
                    <td title={formatDateTime(exploration.started_at)}>
                      {formatRelativeTime(exploration.started_at)}
                    </td>
                    <td>{stats.pages ?? '—'}</td>
                    <td>{stats.features ?? '—'}</td>
                    <td>{tokens > 0 ? tokens.toLocaleString() : '—'}</td>
                    <td className="muted">
                      {exploration.ai_model ?? '—'}
                    </td>
                    <td className="row-actions">
                      <Link
                        className="btn btn-sm"
                        to={`/applications/${appId}/explorations/${exploration.id}`}
                      >
                        Open
                      </Link>
                      {ACTIVE_STATUSES.has(exploration.status) ? (
                        <button
                          type="button"
                          className="btn btn-sm btn-danger"
                          onClick={() => setCancelTarget(exploration)}
                        >
                          Cancel
                        </button>
                      ) : null}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}

      {startOpen ? (
        <ConfirmDialog
          title="Start AI exploration?"
          message={
            <div className="form-grid">
              <label className="field">
                <span>Max pages</span>
                <input
                  className="input"
                  type="number"
                  min={1}
                  max={200}
                  value={maxPages}
                  onChange={(event) => setMaxPages(event.target.value)}
                />
              </label>
              <label className="field">
                <span>Link depth</span>
                <input
                  className="input"
                  type="number"
                  min={0}
                  max={6}
                  value={depth}
                  onChange={(event) => setDepth(event.target.value)}
                />
              </label>
              <label className="field">
                <span>Token budget</span>
                <input
                  className="input"
                  type="number"
                  min={1000}
                  step={1000}
                  value={maxTokens}
                  onChange={(event) => setMaxTokens(event.target.value)}
                />
              </label>
              <p className="muted">
                Requires a running runner and a configured AI model
                (ATP_AI_MODEL + ATP_AI_API_KEY).
              </p>
            </div>
          }
          confirmLabel={startMutation.isPending ? 'Queuing…' : 'Start'}
          onConfirm={() => startMutation.mutateAsync()}
          onClose={() => setStartOpen(false)}
        />
      ) : null}

      {cancelTarget ? (
        <ConfirmDialog
          title="Cancel exploration?"
          message={
            <>
              The queued runner task and any in-flight AI analysis are
              cancelled. Pages already analysed stay in the app map.
            </>
          }
          confirmLabel="Cancel exploration"
          onConfirm={() => cancelMutation.mutateAsync(cancelTarget)}
          onClose={() => setCancelTarget(null)}
        />
      ) : null}
    </div>
  )
}