import { useQuery } from '@tanstack/react-query'
import { NavLink, Outlet } from 'react-router-dom'
import { healthApi } from '../api/endpoints'
import { queryKeys } from '../lib/queryKeys'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', end: true },
  { to: '/applications', label: 'Applications', end: false },
  { to: '/settings', label: 'Settings', end: false },
] as const

/** Sidebar + main region shell shared by every page (roadmap M3 layout/nav). */
export function AppLayout() {
  const readiness = useQuery({
    queryKey: queryKeys.readiness,
    queryFn: healthApi.ready,
    refetchInterval: 30_000,
    retry: false,
  })

  let tone = 'neutral'
  let label = 'Checking backend…'
  if (readiness.isError) {
    tone = 'error'
    label = 'Backend unreachable'
  } else if (readiness.data) {
    if (readiness.data.status === 'degraded') {
      tone = 'error'
      label = 'Backend degraded'
    } else {
      tone = 'ok'
      label = 'Backend connected'
    }
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            ATP
          </span>
          <span className="brand-name">AI Testing Platform</span>
        </div>
        <nav className="nav" aria-label="Main navigation">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                isActive ? 'nav-link active' : 'nav-link'
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <span className={`status-dot dot-${tone}`} aria-hidden="true" />
          <span>{label}</span>
        </div>
      </aside>
      <main className="main">
        <Outlet />
      </main>
    </div>
  )
}
