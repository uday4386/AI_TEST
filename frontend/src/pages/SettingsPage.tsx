import { useQuery } from '@tanstack/react-query'
import { healthApi } from '../api/endpoints'
import { ErrorState } from '../components/ErrorState'
import { LoadingState } from '../components/LoadingState'
import { PageHeader } from '../components/PageHeader'
import { StatusBadge } from '../components/StatusBadge'
import { formatDateTime, formatUptime, humanize } from '../lib/format'
import { queryKeys } from '../lib/queryKeys'

/**
 * M3 settings shell: surfaces the state of backend configuration that is
 * set via environment variables on the backend host. Token rotation UI and
 * AI-provider settings arrive with M4 (runner fleet) and M5 (AI explorer).
 */
export function SettingsPage() {
  const readiness = useQuery({
    queryKey: queryKeys.readiness,
    queryFn: healthApi.ready,
    retry: false,
  })
  const health = useQuery({
    queryKey: queryKeys.health,
    queryFn: healthApi.get,
    retry: false,
  })

  return (
    <div className="page">
      <PageHeader
        title="Settings"
        description="Backend configuration status. Secrets and tokens are configured via environment variables on the backend host (backend/.env) — never through this UI."
      />

      <section>
        <h2 className="section-title">Dependency checks</h2>
        {readiness.isPending ? (
          <LoadingState message="Checking…" />
        ) : readiness.isError ? (
          <ErrorState
            error={readiness.error}
            onRetry={() => readiness.refetch()}
          />
        ) : readiness.data ? (
          <div className="card table-card">
            <table className="table">
              <thead>
                <tr>
                  <th>Check</th>
                  <th>Status</th>
                  <th>Detail</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(readiness.data.checks).map(([name, check]) => (
                  <tr key={name}>
                    <td>{humanize(name)}</td>
                    <td>
                      <StatusBadge status={check.status} />
                    </td>
                    <td className="muted">{check.detail ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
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
        <h2 className="section-title">Security &amp; tokens</h2>
        <div className="card prose-card">
          <ul>
            <li>
              <code>ATP_PLATFORM_TOKEN</code> — optional bearer token guarding
              every resource endpoint (<code>Authorization: Bearer …</code>).
              Unset = open loopback mode (zero-config local default). Health
              endpoints are never guarded.
            </li>
            <li>
              <code>ATP_MASTER_KEY</code> — Fernet key that encrypts credential
              secrets at rest. Without it the vault answers{' '}
              <code>503 vault_not_configured</code> (visible in the checks
              above).
            </li>
            <li>
              <code>ATP_RUNNER_TOKEN</code> — shared token for runner
              endpoints (<code>/api/v1/runner/*</code>); enforcement lands with
              the runner in M4.
            </li>
            <li>
              Interactive API reference: <code>GET /docs</code> on the backend.
              Full security design: <code>docs/SECURITY.md</code>.
            </li>
          </ul>
          <p className="muted">
            AI-provider configuration (OpenRouter-compatible) arrives with the
            explorer in M5; runner fleet management arrives in M4.
          </p>
        </div>
      </section>
    </div>
  )
}
