import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { applicationsApi, healthApi } from '../api/endpoints'
import { EmptyState } from '../components/EmptyState'
import { ErrorState } from '../components/ErrorState'
import { LoadingState } from '../components/LoadingState'
import { PageHeader } from '../components/PageHeader'
import { StatusBadge, VerificationBadge } from '../components/StatusBadge'
import {
  formatDateTime,
  formatRelativeTime,
  formatUptime,
  humanize,
  truncateMiddle,
} from '../lib/format'
import { queryKeys } from '../lib/queryKeys'

/**
 * M3 dashboard shell: live readiness checks, backend identity and an
 * application overview. Recent-runs / runner-fleet panels join here in
 * M4/M6 when their data sources exist.
 */
export function DashboardPage() {
  const readiness = useQuery({
    queryKey: queryKeys.readiness,
    queryFn: healthApi.ready,
    retry: false,
    refetchInterval: 30_000,
  })
  const health = useQuery({
    queryKey: queryKeys.health,
    queryFn: healthApi.get,
    retry: false,
  })
  const applications = useQuery({
    queryKey: queryKeys.applicationList({ limit: 200, offset: 0 }),
    queryFn: () => applicationsApi.list({ limit: 200 }),
    retry: false,
  })

  const recent = [...(applications.data?.items ?? [])]
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
    .slice(0, 5)

  return (
    <div className="page">
      <PageHeader
        title="Dashboard"
        description="System readiness and application overview for this workspace."
      />

      {readiness.isError ? (
        <ErrorState
          error={readiness.error}
          onRetry={() => readiness.refetch()}
          title="Backend not reachable"
        />
      ) : (
        <>
          {readiness.data?.status === 'degraded' ? (
            <div className="banner banner-warn" role="alert">
              Backend is degraded — see the failing checks below.
            </div>
          ) : null}

          <section>
            <h2 className="section-title">System readiness</h2>
            {readiness.isPending ? (
              <LoadingState message="Checking dependencies…" />
            ) : readiness.data ? (
              <div className="card-grid">
                {Object.entries(readiness.data.checks).map(([name, check]) => (
                  <div className="card check-card" key={name}>
                    <div className="check-card-head">
                      <h3>{humanize(name)}</h3>
                      <StatusBadge status={check.status} />
                    </div>
                    {check.detail ? (
                      <p className="check-detail">{check.detail}</p>
                    ) : null}
                  </div>
                ))}
              </div>
            ) : null}
          </section>

          <section>
            <h2 className="section-title">Backend service</h2>
            {health.isPending ? (
              <LoadingState />
            ) : health.isError || !health.data ? (
              <p className="muted">Health endpoint unavailable.</p>
            ) : (
              <div className="card">
                <dl className="kv-grid">
                  <div>
                    <dt>Service</dt>
                    <dd>{health.data.app.name}</dd>
                  </div>
                  <div>
                    <dt>Version</dt>
                    <dd>
                      <code>{health.data.app.version}</code>
                    </dd>
                  </div>
                  <div>
                    <dt>Environment</dt>
                    <dd>{health.data.app.environment}</dd>
                  </div>
                  <div>
                    <dt>Uptime</dt>
                    <dd>{formatUptime(health.data.uptime_seconds)}</dd>
                  </div>
                  <div>
                    <dt>Checked</dt>
                    <dd>{formatDateTime(health.data.timestamp)}</dd>
                  </div>
                </dl>
              </div>
            )}
          </section>

          <section>
            <div className="section-head">
              <h2 className="section-title">Applications</h2>
              <Link className="btn btn-secondary btn-sm" to="/applications">
                Manage applications
              </Link>
            </div>
            {applications.isPending ? (
              <LoadingState />
            ) : applications.isError ? (
              <ErrorState
                error={applications.error}
                onRetry={() => applications.refetch()}
              />
            ) : !applications.data || applications.data.items.length === 0 ? (
              <EmptyState
                title="No applications registered"
                message="Register your first application under test to begin."
                action={
                  <Link className="btn btn-primary" to="/applications">
                    Go to applications
                  </Link>
                }
              />
            ) : (
              <div className="card table-card">
                <p className="muted card-note">
                  {applications.data.total} registered application
                  {applications.data.total === 1 ? '' : 's'} (archived hidden) —
                  recently updated:
                </p>
                <table className="table">
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Base URL</th>
                      <th>Status</th>
                      <th>Connectivity</th>
                      <th>Last verified</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recent.map((app) => (
                      <tr key={app.id}>
                        <td>
                          <Link to={`/applications/${app.id}`}>{app.name}</Link>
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
                          <VerificationBadge result={app.last_verification} />
                        </td>
                        <td>{formatRelativeTime(app.last_verified_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}
