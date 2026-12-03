import { Link } from 'react-router-dom'
import { EmptyState } from '../components/EmptyState'

export function NotFoundPage() {
  return (
    <div className="page">
      <EmptyState
        title="404 — page not found"
        message="That route does not exist in this application."
        action={
          <Link className="btn btn-primary" to="/">
            Back to dashboard
          </Link>
        }
      />
    </div>
  )
}
