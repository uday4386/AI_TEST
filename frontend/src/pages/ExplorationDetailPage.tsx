import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { asApiError } from '../api/client'
import { explorationsApi, scenariosApi } from '../api/endpoints'
import type { AppMap } from '../api/types'
import { ErrorState } from '../components/ErrorState'
import { LoadingState } from '../components/LoadingState'
import { StatusBadge } from '../components/StatusBadge'
import { useToast } from '../components/toasts'
import { formatDateTime } from '../lib/format'
import { queryKeys } from '../lib/queryKeys'

/** One exploration: stats, app map (pages + features) and generation entry. */
export function ExplorationDetailPage() {
  const { id = '', appId = '' } = useParams<{ id: string; appId: string }>()
  const queryClient = useQueryClient()
  const toast = useToast()

  const exploration = useQuery({
    queryKey: queryKeys.exploration(id),
    queryFn: () => explorationsApi.get(id),
    retry: false,
    refetchInterval: (query) =>
      ['queued', 'running'].includes(query.state.data?.status ?? '')
        ? 3000
        : false,
  })
  const appMap = useQuery({
    queryKey: queryKeys.appMap(id),
    queryFn: () => explorationsApi.appMap(id),
    retry: false,
    enabled: exploration.data?.status === 'completed',
  })

  const generateMutation = useMutation({
    mutationFn: () =>
      scenariosApi.generate(appId || exploration.data?.application_id || '', {
        exploration_id: id,
      }),
    onSuccess: (task) => {
      queryClient.invalidateQueries({
        queryKey: queryKeys.scenarios(appId || exploration.data?.application_id || ''),
      })
      toast.notifySuccess(
        'Scenario generation queued',
        `Task ${task.task_id.slice(0, 8)}… — drafts appear in the Scenarios tab.`,
      )
    },
    onError: (error) => {
      const apiError = asApiError(error)
      toast.notifyError(
        error,
        apiError?.code === 'exploration_not_completed'
          ? 'Exploration not finished yet'
          : undefined,
      )
    },
  })

  if (exploration.isPending) {
    return (
      <div className="page">
        <LoadingState message="Loading exploration…" />
      </div>
    )
  }
  if (exploration.isError || !exploration.data) {
    return (
      <div className="page">
        <Link className="back-link" to={`/applications/${appId}`}>
          ← Application
        </Link>
        <ErrorState
          error={exploration.error}
          title="Exploration not found"
          onRetry={() => exploration.refetch()}
        />
      </div>
    )
  }

  const data = exploration.data
  const stats = data.stats ?? {}
  const map = appMap.data

  return (
    <div className="page">
      <Link className="back-link" to={`/applications/${appId}`}>
        ← {appId ? 'Application' : 'Back'}
      </Link>

      <header className="detail-header">
        <div>
          <div className="detail-title-row">
            <h1>Exploration</h1>
            <StatusBadge status={data.status} />
          </div>
          <p className="detail-url">
            <code>{data.config?.start_url ?? '—'}</code>
          </p>
        </div>
        <div className="page-actions">
          {data.status === 'completed' ? (
            <button
              type="button"
              className="btn btn-primary"
              disabled={generateMutation.isPending}
              onClick={() => generateMutation.mutate()}
            >
              {generateMutation.isPending ? 'Queuing…' : 'Generate scenarios'}
            </button>
          ) : null}
        </div>
      </header>

      <div className="card">
        <h2>Stats</h2>
        <dl className="detail-grid">
          <div>
            <dt>Status</dt>
            <dd>
              <StatusBadge status={data.status} />
            </dd>
          </div>
          <div>
            <dt>AI model</dt>
            <dd>{data.ai_model ?? '—'}</dd>
          </div>
          <div>
            <dt>Pages</dt>
            <dd>{stats.pages ?? '—'}</dd>
          </div>
          <div>
            <dt>Features</dt>
            <dd>{stats.features ?? '—'}</dd>
          </div>
          <div>
            <dt>Tokens used</dt>
            <dd>
              {(stats.tokens?.total_tokens ?? 0).toLocaleString()}
              {stats.tokens?.total_tokens ? ` of ${(data.config?.max_tokens ?? 0).toLocaleString()} budget` : ''}
            </dd>
          </div>
          <div>
            <dt>Started</dt>
            <dd>{formatDateTime(data.started_at)}</dd>
          </div>
          <div>
            <dt>Finished</dt>
            <dd>{formatDateTime(data.finished_at)}</dd>
          </div>
        </dl>
        {stats.error ? <p className="error-text">{stats.error}</p> : null}
        {stats.errors?.length ? (
          <details>
            <summary>{stats.errors.length} per-page warning(s)</summary>
            <ul className="error-list">
              {stats.errors.map((entry, index) => (
                <li key={index}>{entry}</li>
              ))}
            </ul>
          </details>
        ) : null}
      </div>

      {data.status === 'completed' ? (
        appMap.isPending ? (
          <LoadingState message="Loading app map…" />
        ) : appMap.isError || !map ? (
          <ErrorState
            error={appMap.error}
            onRetry={() => appMap.refetch()}
          />
        ) : (
          <AppMapPanel map={map} />
        )
      ) : (
        <div className="card">
          <p className="muted">
            The app map appears once the exploration completes. Progress
            streams over SSE at{' '}
            <code>/api/v1/explorations/{id}/events</code>.
          </p>
        </div>
      )}
    </div>
  )
}

function AppMapPanel({ map }: { map: AppMap }) {
  const featuresByPage = new Map<string, AppMap['features']>()
  for (const feature of map.features) {
    const key = feature.page_id ?? 'unassigned'
    featuresByPage.set(key, [...(featuresByPage.get(key) ?? []), feature])
  }
  return (
    <div className="card">
      <h2>App map</h2>
      {map.pages.length === 0 ? (
        <p className="muted">No pages were captured.</p>
      ) : (
        map.pages.map((page) => (
          <section key={page.id} className="app-map-page">
            <h3>
              {page.title ?? page.url}{' '}
              <span className="muted">
                {page.title ? <code>{page.url}</code> : null}
              </span>
            </h3>
            {(featuresByPage.get(page.id) ?? []).length === 0 ? (
              <p className="muted">No features discovered on this page.</p>
            ) : (
              <ul className="feature-list">
                {(featuresByPage.get(page.id) ?? []).map((feature) => (
                  <li key={feature.id}>
                    <strong>{feature.name}</strong>{' '}
                    <span className="badge">{feature.kind}</span>
                    {feature.description ? (
                      <span className="muted"> — {feature.description}</span>
                    ) : null}
                    {feature.location?.selector ? (
                      <code className="feature-selector">
                        {String(feature.location.selector)}
                      </code>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </section>
        ))
      )}
    </div>
  )
}