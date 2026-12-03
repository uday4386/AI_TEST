import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { asApiError } from '../api/client'
import { scenariosApi } from '../api/endpoints'
import { ErrorState } from '../components/ErrorState'
import { LoadingState } from '../components/LoadingState'
import { StatusBadge } from '../components/StatusBadge'
import { useToast } from '../components/toasts'
import { formatDateTime } from '../lib/format'

/** Scenario detail: review the steps, edit metadata, drive the lifecycle. */
export function ScenarioDetailPage() {
  const { id = '' } = useParams<{ id: string }>()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [editing, setEditing] = useState(false)
  const [title, setTitle] = useState('')
  const [rationale, setRationale] = useState('')
  const [stepsJson, setStepsJson] = useState('')
  const [stepsError, setStepsError] = useState<string | null>(null)

  const scenario = useQuery({
    queryKey: ['scenarios', 'detail', id],
    queryFn: () => scenariosApi.get(id),
    retry: false,
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['scenarios'] })
    queryClient.invalidateQueries({ queryKey: ['applications'] })
  }

  const updateMutation = useMutation({
    mutationFn: () => {
      let parsed: unknown
      try {
        parsed = JSON.parse(stepsJson)
      } catch (error) {
        setStepsError(`Invalid JSON: ${(error as Error).message}`)
        throw error
      }
      if (!Array.isArray(parsed) || parsed.length === 0) {
        setStepsError('Steps must be a non-empty JSON array')
        throw new Error('steps must be a non-empty array')
      }
      setStepsError(null)
      return scenariosApi.update(id, {
        title: title.trim() || undefined,
        rationale: rationale || null,
        steps: parsed as Array<Record<string, unknown>>,
      })
    },
    onSuccess: () => {
      invalidate()
      setEditing(false)
      toast.notifySuccess('Scenario updated')
    },
    onError: (error) => {
      const apiError = asApiError(error)
      if (apiError?.code === 'validation_error' || apiError?.code === 'invalid_steps') {
        setStepsError(apiError.message)
      }
      toast.notifyError(error, 'Could not update scenario')
    },
  })

  const statusMutation = useMutation({
    mutationFn: (action: 'approve' | 'reject') =>
      action === 'approve' ? scenariosApi.approve(id) : scenariosApi.reject(id),
    onSuccess: (_data, action) => {
      invalidate()
      toast.notifySuccess(`Scenario ${action === 'approve' ? 'approved' : 'rejected'}`)
    },
    onError: (error) => toast.notifyError(error, 'Could not update status'),
  })

  const archiveMutation = useMutation({
    mutationFn: () => scenariosApi.remove(id),
    onSuccess: () => {
      invalidate()
      toast.notifySuccess('Scenario archived')
    },
    onError: (error) => toast.notifyError(error, 'Could not archive scenario'),
  })

  if (scenario.isPending) {
    return (
      <div className="page">
        <LoadingState message="Loading scenario…" />
      </div>
    )
  }
  if (scenario.isError || !scenario.data) {
    return (
      <div className="page">
        <Link className="back-link" to="/applications">
          ← Applications
        </Link>
        <ErrorState
          error={scenario.error}
          title="Scenario not found"
          onRetry={() => scenario.refetch()}
        />
      </div>
    )
  }

  const data = scenario.data

  function startEditing() {
    setTitle(data.title)
    setRationale(data.rationale ?? '')
    setStepsJson(JSON.stringify(data.steps, null, 2))
    setStepsError(null)
    setEditing(true)
  }

  return (
    <div className="page">
      <Link className="back-link" to="/applications">
        ← Applications
      </Link>

      <header className="detail-header">
        <div>
          <div className="detail-title-row">
            <h1>{data.title}</h1>
            <StatusBadge status={data.status} />
            {data.selected ? <span className="badge badge-ok">selected</span> : null}
          </div>
          <p className="detail-url">
            {data.category} · {data.priority} · {data.steps.length} steps ·
            updated {formatDateTime(data.updated_at)}
          </p>
        </div>
        <div className="page-actions">
          {data.status === 'draft' || data.status === 'rejected' ? (
            <button
              type="button"
              className="btn btn-primary"
              disabled={statusMutation.isPending}
              onClick={() => statusMutation.mutate('approve')}
            >
              Approve
            </button>
          ) : null}
          {data.status !== 'rejected' && data.status !== 'archived' ? (
            <button
              type="button"
              className="btn btn-secondary"
              disabled={statusMutation.isPending}
              onClick={() => statusMutation.mutate('reject')}
            >
              Reject
            </button>
          ) : null}
          {data.status !== 'archived' ? (
            <button
              type="button"
              className="btn btn-danger"
              disabled={archiveMutation.isPending}
              onClick={() => archiveMutation.mutateAsync()}
            >
              Archive
            </button>
          ) : null}
        </div>
      </header>

      {data.rationale ? (
        <div className="card">
          <h2>Why this scenario matters</h2>
          <p>{data.rationale}</p>
        </div>
      ) : null}

      <div className="card">
        <div className="card-header-row">
          <h2>Steps</h2>
          {!editing ? (
            <button type="button" className="btn btn-sm" onClick={startEditing}>
              Edit
            </button>
          ) : null}
        </div>
        {editing ? (
          <div className="form-grid">
            <label className="field">
              <span>Title</span>
              <input
                className="input"
                type="text"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
              />
            </label>
            <label className="field">
              <span>Rationale</span>
              <textarea
                className="input"
                rows={2}
                value={rationale}
                onChange={(event) => setRationale(event.target.value)}
              />
            </label>
            <label className="field">
              <span>Steps (JSON, declarative action language)</span>
              <textarea
                rows={12}
                className="input input-mono"
                value={stepsJson}
                onChange={(event) => setStepsJson(event.target.value)}
              />
            </label>
            {stepsError ? <p className="error-text">{stepsError}</p> : null}
            <div className="page-actions">
              <button
                type="button"
                className="btn"
                onClick={() => setEditing(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={updateMutation.isPending}
                onClick={() => updateMutation.mutate()}
              >
                {updateMutation.isPending ? 'Saving…' : 'Save'}
              </button>
            </div>
          </div>
        ) : (
          <ol className="step-list">
            {data.steps.map((step, index) => (
              <li key={index}>
                <code>
                  {step.action}
                  {Object.entries(step)
                    .filter(([key]) => key !== 'action')
                    .map(([key, value]) => ` ${key}="${String(value)}"`)
                    .join('')}
                </code>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  )
}