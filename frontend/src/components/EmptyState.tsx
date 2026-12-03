import type { ReactNode } from 'react'

export function EmptyState({
  title,
  message,
  action,
}: {
  title: string
  message?: string
  action?: ReactNode
}) {
  return (
    <div className="state-panel state-empty">
      <h2>{title}</h2>
      {message ? <p>{message}</p> : null}
      {action}
    </div>
  )
}
