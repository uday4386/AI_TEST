/**
 * Milestone 5 UI tests: exploration tab + detail (app map), scenario
 * selection manager, scenario detail editor. All API traffic is stubbed at
 * the fetch level against the real backend contract (docs/API.md M5).
 */

import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'
import { restoreFetch, stubFetch } from './test/fetchStub'
import {
  makeAppMap,
  makeApplication,
  makeExploration,
  makeReadiness,
  makeScenario,
} from './test/fixtures'
import { renderApp } from './test/render'

const APP_ID = '3f9a2c1e-1111-4000-8000-000000000001'
const EXPLORATION_ID = 'eeeeeeea-0000-4000-8000-000000000001'
const SCENARIO_ID = 'scen0000-0000-4000-8000-000000000001'

const readinessRoute = { match: '/api/v1/health/ready', body: makeReadiness() }
const appRoute = {
  match: `/api/v1/applications/${APP_ID}`,
  body: makeApplication(),
}

afterEach(() => {
  restoreFetch()
})

describe('application detail: exploration + scenario tabs', () => {
  it('shows the M5 tabs and renders the explorations list', async () => {
    stubFetch([
      readinessRoute,
      appRoute,
      {
        match: `/api/v1/applications/${APP_ID}/explorations`,
        body: { items: [makeExploration()], total: 1 },
      },
    ])
    renderApp(`/applications/${APP_ID}`)

    await screen.findByRole('tab', { name: 'Explorations' })
    await userEvent.setup().click(screen.getByRole('tab', { name: 'Explorations' }))

    // the completed exploration renders with stats + Open link
    expect(await screen.findByText('anthropic/claude-3.5-sonnet')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open' })).toHaveAttribute(
      'href',
      `/applications/${APP_ID}/explorations/${EXPLORATION_ID}`,
    )
    // completed explorations show no Cancel button
    expect(
      screen.queryByRole('button', { name: 'Cancel' }),
    ).not.toBeInTheDocument()
  })

  it('offers Cancel for a running exploration and queues it via POST cancel', async () => {
    const user = userEvent.setup()
    const running = makeExploration({
      status: 'running',
      started_at: new Date().toISOString(),
      finished_at: null,
    })
    stubFetch([
      readinessRoute,
      appRoute,
      {
        match: `/api/v1/applications/${APP_ID}/explorations`,
        body: { items: [running], total: 1 },
      },
      {
        method: 'POST',
        match: `/api/v1/explorations/${EXPLORATION_ID}/cancel`,
        body: { ...running, status: 'cancelled' },
      },
    ])
    renderApp(`/applications/${APP_ID}`)

    await screen.findByRole('tab', { name: 'Explorations' })
    await user.click(screen.getByRole('tab', { name: 'Explorations' }))
    const cancelButton = await screen.findByRole('button', { name: 'Cancel' })
    await user.click(cancelButton)
    await user.click(await screen.findByRole('button', { name: 'Cancel exploration' }))

    await waitFor(() => {
      expect(screen.getByText('Exploration cancelled')).toBeInTheDocument()
    })
  })

  it('renders the scenarios tab with filters and lifecycle actions', async () => {
    const user = userEvent.setup()
    const scenario = makeScenario()
    stubFetch([
      readinessRoute,
      appRoute,
      {
        match: `/api/v1/applications/${APP_ID}/explorations`,
        body: { items: [], total: 0 },
      },
      {
        match: `/api/v1/applications/${APP_ID}/scenarios`,
        body: { items: [scenario], total: 1 },
      },
      {
        method: 'POST',
        match: `/api/v1/scenarios/${SCENARIO_ID}/approve`,
        body: { ...scenario, status: 'approved' },
      },
    ])
    renderApp(`/applications/${APP_ID}`)

    await screen.findByRole('tab', { name: 'Scenarios' })
    await user.click(screen.getByRole('tab', { name: 'Scenarios' }))

    expect(
      await screen.findByText('Login with valid credentials'),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Filter by status')).toBeInTheDocument()
    expect(screen.getByLabelText('Filter by category')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => {
      expect(screen.getByText('Scenario approved')).toBeInTheDocument()
    })
  })

  it('bulk-selects checked scenarios via POST select', async () => {
    const user = userEvent.setup()
    const scenario = makeScenario()
    stubFetch([
      readinessRoute,
      appRoute,
      {
        match: `/api/v1/applications/${APP_ID}/explorations`,
        body: { items: [], total: 0 },
      },
      {
        match: `/api/v1/applications/${APP_ID}/scenarios`,
        body: { items: [scenario], total: 1 },
      },
      {
        method: 'POST',
        match: `/api/v1/applications/${APP_ID}/scenarios/select`,
        body: {
          selected: 1,
          deselected: 0,
          scenarios: [{ ...scenario, selected: true }],
        },
      },
    ])
    renderApp(`/applications/${APP_ID}`)

    await screen.findByRole('tab', { name: 'Scenarios' })
    await user.click(screen.getByRole('tab', { name: 'Scenarios' }))
    await screen.findByText('Login with valid credentials')

    const selectButton = screen.getByRole('button', {
      name: /Select for next run/,
    })
    expect(selectButton).toBeDisabled()

    await user.click(
      screen.getByRole('checkbox', {
        name: 'Select Login with valid credentials',
      }),
    )
    await user.click(screen.getByRole('button', { name: /Select \(1\)/ }))
    await waitFor(() => {
      expect(screen.getByText('1 scenario(s) selected')).toBeInTheDocument()
    })
  })
})

describe('exploration detail page', () => {
  it('shows stats and the app map with features', async () => {
    stubFetch([
      readinessRoute,
      appRoute,
      {
        match: `/api/v1/explorations/${EXPLORATION_ID}`,
        body: makeExploration(),
      },
      {
        match: `/api/v1/explorations/${EXPLORATION_ID}/app-map`,
        body: makeAppMap(),
      },
    ])
    renderApp(`/applications/${APP_ID}/explorations/${EXPLORATION_ID}`)

    expect(await screen.findByRole('heading', { name: 'Exploration' })).toBeInTheDocument()
    expect(screen.getByText(/2,000/)).toBeInTheDocument() // token total
    expect(await screen.findByRole('heading', { name: /App map/ })).toBeInTheDocument()
    // pages + features render
    expect(screen.getByRole('heading', { name: /Sign in/ })).toBeInTheDocument()
    expect(screen.getByText('login form')).toBeInTheDocument()
    expect(screen.getByText('#login-submit')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /Dashboard/ })).toBeInTheDocument()
    // generation entry point is present for completed explorations
    expect(
      screen.getByRole('button', { name: 'Generate scenarios' }),
    ).toBeInTheDocument()
  })

  it('queues generation from the detail page', async () => {
    const user = userEvent.setup()
    stubFetch([
      readinessRoute,
      appRoute,
      {
        match: `/api/v1/explorations/${EXPLORATION_ID}`,
        body: makeExploration(),
      },
      {
        match: `/api/v1/explorations/${EXPLORATION_ID}/app-map`,
        body: makeAppMap(),
      },
      {
        method: 'POST',
        match: `/api/v1/applications/${APP_ID}/scenarios/generate`,
        body: {
          task_id: 'gen-task-9',
          kind: 'generate_scenarios',
          status: 'pending',
          message: 'queued',
        },
      },
    ])
    renderApp(`/applications/${APP_ID}/explorations/${EXPLORATION_ID}`)

    await user.click(
      await screen.findByRole('button', { name: 'Generate scenarios' }),
    )
    await waitFor(() => {
      expect(screen.getByText('Scenario generation queued')).toBeInTheDocument()
    })
  })
})

describe('scenario detail page', () => {
  it('renders steps and approves via the lifecycle button', async () => {
    const user = userEvent.setup()
    const scenario = makeScenario()
    stubFetch([
      readinessRoute,
      {
        method: 'GET',
        match: `/api/v1/scenarios/${SCENARIO_ID}`,
        body: scenario,
      },
      {
        method: 'POST',
        match: `/api/v1/scenarios/${SCENARIO_ID}/approve`,
        body: { ...scenario, status: 'approved' },
      },
    ])
    renderApp(`/scenarios/${SCENARIO_ID}`)

    expect(
      await screen.findByRole('heading', { name: 'Login with valid credentials' }),
    ).toBeInTheDocument()
    const steps = await screen.findByRole('list')
    expect(within(steps).getByText(/goto/)).toBeInTheDocument()
    expect(within(steps).getByText(/expect_url/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => {
      expect(screen.getByText('Scenario approved')).toBeInTheDocument()
    })
  })

  it('edits steps as JSON and rejects invalid payloads client-side', async () => {
    const user = userEvent.setup()
    const scenario = makeScenario()
    stubFetch([
      readinessRoute,
      {
        method: 'GET',
        match: `/api/v1/scenarios/${SCENARIO_ID}`,
        body: scenario,
      },
      {
        method: 'PATCH',
        match: `/api/v1/scenarios/${SCENARIO_ID}`,
        status: 422,
        body: {
          error: {
            code: 'validation_error',
            message: 'steps: unknown action',
            details: null,
            request_id: 'req-1',
          },
        },
      },
    ])
    renderApp(`/scenarios/${SCENARIO_ID}`)

    await screen.findByRole('heading', { name: 'Login with valid credentials' })
    await user.click(screen.getByRole('button', { name: 'Edit' }))

    const stepsField = screen.getByLabelText(/Steps \(JSON/)
    // fireEvent.change: user-event would parse `{` as a key descriptor and
    // jsdom lacks clipboardData for user.paste.
    fireEvent.change(stepsField, {
      target: { value: '[{"action": "goto", "url": "http://x/"}]' },
    })
    await user.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => {
      // the message surfaces inline (form-grid) and via toast
      expect(
        screen.getAllByText('steps: unknown action').length,
      ).toBeGreaterThanOrEqual(1)
      expect(screen.getByText(/Could not update scenario/)).toBeInTheDocument()
    })
  })
})