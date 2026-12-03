import { asApiError } from '../api/client'

interface ErrorStateProps {
  error: unknown
  onRetry?: () => void
  title?: string
}

/** Full-panel error view: message + error code + request id for support. */
export function ErrorState({ error, onRetry, title }: ErrorStateProps) {
  const apiError = asApiError(error)
  const message =
    apiError?.message ??
    (error instanceof Error ? error.message : 'Something went wrong.')

  return (
    <div className="state-panel state-error" role="alert">
      <h2>{title ?? (apiError ? apiError.code : 'Something went wrong')}</h2>
      <p>{message}</p>
      {apiError ? (
        <dl className="kv-inline">
          <div>
            <dt>code</dt>
            <dd>
              <code>{apiError.code}</code>
            </dd>
          </div>
          {apiError.requestId ? (
            <div>
              <dt>request id</dt>
              <dd>
                <code>{apiError.requestId}</code>
              </dd>
            </div>
          ) : null}
          {apiError.status ? (
            <div>
              <dt>HTTP</dt>
              <dd>
                <code>{apiError.status}</code>
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}
      {onRetry ? (
        <button type="button" className="btn btn-secondary" onClick={onRetry}>
          Retry
        </button>
      ) : null}
    </div>
  )
}
