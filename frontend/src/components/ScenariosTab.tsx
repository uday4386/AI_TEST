import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { asApiError } from '../api/client'
import { explorationsApi, scenariosApi } from '../api/endpoints'
import type { Scenario, ScenarioStatus } from '../api/types'
import type { ScenarioListParams } from '../api/endpoints'
import { formatRelativeTime } from '../lib/format'
import { queryKeys } from '../lib/queryKeys'
import { ConfirmDialog } from './ConfirmDialog'
import { EmptyState } from './EmptyState'
import { ErrorState } from './ErrorState'
import { LoadingState } from './LoadingState'
import { StatusBadge } from './StatusBadge'
import { useToast } from './toasts'

const STATUS_FILTERS: Array<{ value: string; label: string }> = [
  { value: '', label: 'All statuses' },
  { value: 'draft', label: 'Draft' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'archived', label: 'Archived' },
]

const CATEGORY_FILTERS = [
  '',
  'smoke',
  'navigation',
  'form_validation',
  'edge_case',
  'regression',
]

/** Scenario Selection Manager: review, approve/reject, select for runs. */
export function ScenariosTab({ appId }: { appId: string }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [status, setStatus] = useState('')
  const [category, setCategory] = useState('')
  const [selectedOnly, setSelectedOnly] = useState(false)
  const [checked, setChecked] = useState<Set<string>>(new Set())
  const [archiveTarget, setArchiveTarget] = useState<Scenario | null>(null)

  const params: ScenarioListParams = {
    ...(status ? { status: status as ScenarioStatus } : {}),
    ...(category ? { category } : {}),
    ...(selectedOnly ? { selected: true } : {}),
  }
  const scenarios = useQuery({
    queryKey: [...queryKeys.scenarios(appId), params],
    queryFn: () => scenariosApi.list(appId, params),
    retry: false,
  })
  const explorations = useQuery({
    queryKey: queryKeys.explorations(appId),
    queryFn: () => explorationsApi.list(appId, { limit: 50 }),
    retry: false,
  })

  const completedExplorations = (explorations.data?.items ?? []).filter(
    (exploration) => exploration.status === 'completed',
  )
  const [generateFrom, setGenerateFrom] = useState('')

  const generateMutation = useMutation({
    mutationFn: (explorationId: string) =>
      scenariosApi.generate(appId, { exploration_id: explorationId }),
    onSuccess: (task) => {
      queryClient.invalidateQueries({ queryKey: queryKeys.scenarios(appId) })
      toast.notifySuccess(
        'Generation queued',
        `Task ${task.task_id.slice(0, 8)}… — new drafts appear here when the runner finishes.`,
      )
    },
    onError: (error) => {
      const apiError = asApiError(error)
      toast.notifyError(
        error,
        apiError?.code === 'exploration_not_completed'
          ? 'Exploration not finished'
          : apiError?.code === 'ai_not_configured'
            ? 'AI not configured'
            : undefined,
      )
    },
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: queryKeys.scenarios(appId) })
  }

  const approveMutation = useMutation({
    mutationFn: (scenario: Scenario) => scenariosApi.approve(scenario.id),
    onSuccess: (_data, scenario) => {
      invalidate()
      toast.notifySuccess('Scenario approved', scenario.title)
    },
    onError: (error) => toast.notifyError(error, 'Could not approve scenario'),
  })
  const rejectMutation = useMutation({
    mutationFn: (scenario: Scenario) => scenariosApi.reject(scenario.id),
    onSuccess: (_data, scenario) => {
      invalidate()
      toast.notifySuccess('Scenario rejected', scenario.title)
    },
    onError: (error) => toast.notifyError(error, 'Could not reject scenario'),
  })
  const archiveMutation = useMutation({
    mutationFn: (scenario: Scenario) => scenariosApi.remove(scenario.id),
    onSuccess: (_data, scenario) => {
      invalidate()
      toast.notifySuccess('Scenario archived', scenario.title)
      setArchiveTarget(null)
    },
    onError: (error) => toast.notifyError(error, 'Could not archive scenario'),
  })
  const selectMutation = useMutation({
    mutationFn: (ids: string[]) => scenariosApi.select(appId, ids),
    onSuccess: (result) => {
      invalidate()
      setChecked(new Set())
      toast.notifySuccess(
        `${result.selected} scenario(s) selected`,
        result.deselected > 0
          ? `${result.deselected} previously selected scenario(s) deselected.`
          : undefined,
      )
    },
    onError: (error) => toast.notifyError(error, 'Could not update selection'),
  })

  // Drop stale checks when the list changes.
  useEffect(() => {
    setChecked((current) => {
      const ids = new Set((scenarios.data?.items ?? []).map((item) => item.id))
      const next = new Set([...current].filter((id) => ids.has(id)))
      return next.size === current.size ? current : next
    })
  }, [scenarios.data])

  const items = scenarios.data?.items ?? []

  function toggle(id: string) {
    setChecked((current) => {
      const next = new Set(current)
      if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }

  return (
    <div className="tab-panel">
      <div className="tab-toolbar">
        <p className="muted">
          Generated and hand-written test scenarios. Approve what you trust,
          then select the scenarios for the next test run. Steps use the
          declarative action language the runner executes.
        </p>
        <div className="toolbar-actions">
          <select
            className="input"
            aria-label="Generate from exploration"
            value={generateFrom}
            onChange={(event) => setGenerateFrom(event.target.value)}
          >
            <option value="">Generate from…</option>
            {completedExplorations.map((exploration) => (
              <option key={exploration.id} value={exploration.id}>
                Exploration {exploration.id.slice(0, 8)} (
                {exploration.stats?.pages ?? 0} pages)
              </option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={!generateFrom || generateMutation.isPending}
            onClick={() => generateMutation.mutate(generateFrom)}
          >
            {generateMutation.isPending ? 'Queuing…' : 'Generate scenarios'}
          </button>
        </div>
      </div>

      <div className="filter-bar">
        <select
          className="input"
          aria-label="Filter by status"
          value={status}
          onChange={(event) => setStatus(event.target.value)}
        >
          {STATUS_FILTERS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <select
          className="input"
          aria-label="Filter by category"
          value={category}
          onChange={(event) => setCategory(event.target.value)}
        >
          {CATEGORY_FILTERS.map((option) => (
            <option key={option || 'all'} value={option}>
              {option ? option : 'All categories'}
            </option>
          ))}
        </select>
        <label className="checkbox-label">
          <input
            type="checkbox"
            checked={selectedOnly}
            onChange={(event) => setSelectedOnly(event.target.checked)}
          />
          Selected only
        </label>
        <button
          type="button"
          className="btn btn-sm btn-primary"
          disabled={checked.size === 0 || selectMutation.isPending}
          onClick={() => selectMutation.mutateAsync([...checked])}
        >
          {checked.size > 0
            ? `Select (${checked.size}) for next run`
            : 'Select for next run'}
        </button>
      </div>

      {scenarios.isError ? (
        <ErrorState error={scenarios.error} onRetry={() => scenarios.refetch()} />
      ) : scenarios.isPending ? (
        <LoadingState message="Loading scenarios…" />
      ) : items.length === 0 ? (
        <EmptyState
          title="No scenarios yet"
          message="Generate scenarios from a completed exploration, or approve existing drafts."
        />
      ) : (
        <div className="card table-card">
          <table className="table">
            <thead>
              <tr>
                <th aria-label="Select" />
                <th>Title</th>
                <th>Category</th>
                <th>Priority</th>
                <th>Status</th>
                <th>Steps</th>
                <th>Updated</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {items.map((scenario) => (
                <tr key={scenario.id}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Select ${scenario.title}`}
                      checked={checked.has(scenario.id)}
                      disabled={scenario.status === 'archived'}
                      onChange={() => toggle(scenario.id)}
                    />
                  </td>
                  <td>
                    <Link to={`/scenarios/${scenario.id}`}>
                      <strong>{scenario.title}</strong>
                    </Link>
                    {scenario.selected ? (
                      <span className="badge badge-ok">selected</span>
                    ) : null}
                    {scenario.rationale ? (
                      <p className="muted scenario-rationale">
                        {scenario.rationale}
                      </p>
                    ) : null}
                  </td>
                  <td>{scenario.category}</td>
                  <td>{scenario.priority}</td>
                  <td>
                    <StatusBadge status={scenario.status} />
                  </td>
                  <td>{scenario.steps.length}</td>
                  <td title={formatRelativeTime(scenario.updated_at)}>
                    {formatRelativeTime(scenario.updated_at)}
                  </td>
                  <td className="row-actions">
                    {scenario.status === 'draft' ||
                    scenario.status === 'rejected' ? (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => approveMutation.mutate(scenario)}
                      >
                        Approve
                      </button>
                    ) : null}
                    {scenario.status !== 'rejected' &&
                    scenario.status !== 'archived' ? (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => rejectMutation.mutate(scenario)}
                      >
                        Reject
                      </button>
                    ) : null}
                    {scenario.status !== 'archived' ? (
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        onClick={() => setArchiveTarget(scenario)}
                      >
                        Archive
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {archiveTarget ? (
        <ConfirmDialog
          title="Archive scenario?"
          message={
            <>
              <strong>{archiveTarget.title}</strong> is archived (soft
              delete). It stays in the database for audit and can be restored
              to draft.
            </>
          }
          confirmLabel="Archive"
          onConfirm={() => archiveMutation.mutateAsync(archiveTarget)}
          onClose={() => setArchiveTarget(null)}
        />
      ) : null}
    </div>
  )
}