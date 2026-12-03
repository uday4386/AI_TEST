import { Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/AppLayout'
import { ApplicationDetailPage } from './pages/ApplicationDetailPage'
import { ApplicationsPage } from './pages/ApplicationsPage'
import { DashboardPage } from './pages/DashboardPage'
import { ExplorationDetailPage } from './pages/ExplorationDetailPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { ScenarioDetailPage } from './pages/ScenarioDetailPage'
import { SettingsPage } from './pages/SettingsPage'

export function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<DashboardPage />} />
        <Route path="applications" element={<ApplicationsPage />} />
        <Route path="applications/:id" element={<ApplicationDetailPage />} />
        <Route
          path="applications/:appId/explorations/:id"
          element={<ExplorationDetailPage />}
        />
        <Route path="scenarios/:id" element={<ScenarioDetailPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}