/**
 * UI smoke tests against the real API contract (stubbed at fetch level):
 * list rendering from the Page envelope, client-side filtering, form
 * validation before submit, error envelope surfacing (code + request id)
 * and the readiness dashboard.
 */

import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'
import { restoreFetch, stubFetch } from './test/fetchStub'
import {
  errorEnvelope,
  makeApplication,
  makeHealth,
  makeReadiness,
} from './test/fixtures'
import { renderApp } from './test/render'

const readinessRoute = {
  match: '/api/v1/health/ready',
  body: makeReadiness(),
}

afterEach(() => {
  restoreFetch()
})

describe('applications list', () => {
  it('renders rows from the Page envelope with status + connectivity badges', async () => {
    stubFetch([
      readinessRoute,
      {
        match: '/api/v1/applications',
        body: { items: [makeApplication()], total: 1 },
      },
    ])
    renderApp('/applications')

    expect(
      await screen.findByRole('link', { name: 'Acme Demo (target)' }),
    ).toBeInTheDocument()
    expect(screen.getByText('http://127.0.0.1:9000')).toBeInTheDocument()
    expect(screen.getByText('active')).toBeInTheDocument()
    expect(screen.getByText(/reachable/)).toBeInTheDocument()
  })

  it('filters rows client-side as the user types', async () => {
    const user = userEvent.setup()
    stubFetch([
      readinessRoute,
      {
        match: '/api/v1/applications',
        body: {
          items: [
            makeApplication(),
            makeApplication({
              id: '3f9a2c1e-2222-4000-8000-000000000002',
              name: 'Billing Portal',
              base_url: 'http://localhost:3000',
            }),
          ],
          total: 2,
        },
      },
    ])
    renderApp('/applications')

    await screen.findByRole('link', { name: 'Acme Demo (target)' })
    await user.type(
      screen.getByRole('searchbox', { name: 'Filter applications' }),
      'Billing',
    )

    await waitFor(() => {
      expect(
        screen.queryByRole('link', { name: 'Acme Demo (target)' }),
      ).not.toBeInTheDocument()
    })
    expect(
      screen.getByRole('link', { name: 'Billing Portal' }),
    ).toBeInTheDocument()
  })

  it('surfaces error code and request id when the API fails', async () => {
    stubFetch([
      readinessRoute,
      {
        match: '/api/v1/applications',
        status: 500,
        body: errorEnvelope('internal_error', 'boom', 'req-42'),
      },
    ])
    renderApp('/applications')

    expect(await screen.findByText('req-42')).toBeInTheDocument()
    expect(screen.getAllByText('internal_error').length).toBeGreaterThan(0)
    expect(screen.getByText('boom')).toBeInTheDocument()
  })
})

describe('register application dialog', () => {
  it('submits a valid web link and confirms with a credentials next-step hint', async () => {
    const user = userEvent.setup()
    const { calls } = stubFetch([
      readinessRoute,
      {
        match: '/api/v1/applications',
        method: 'POST',
        status: 201,
        body: makeApplication({
          name: 'Procurement Excellence',
          base_url: 'https://example.pilogcloud.com/pe/login',
        }),
      },
      {
        match: '/api/v1/applications',
        method: 'GET',
        body: { items: [], total: 0 },
      },
    ])
    renderApp('/applications')

    await user.click(
      await screen.findByRole('button', { name: 'Register application' }),
    )
    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText(/Name/), 'Procurement Excellence')
    await user.type(
      within(dialog).getByLabelText(/Base URL/),
      'https://example.pilogcloud.com/pe/login',
    )
    await user.click(
      within(dialog).getByRole('button', { name: 'Register application' }),
    )

    await waitFor(() => {
      expect(
        calls.filter((call) => call.init?.method === 'POST'),
      ).toHaveLength(1)
    })
    expect(await screen.findByText('Application registered')).toBeInTheDocument()
    expect(screen.getByText(/store login credentials/)).toBeInTheDocument()
  })

  it('validates the base URL client-side and never submits invalid data', async () => {
    const user = userEvent.setup()
    const { calls } = stubFetch([
      readinessRoute,
      { match: '/api/v1/applications', body: { items: [], total: 0 } },
    ])
    renderApp('/applications')

    await user.click(
      await screen.findByRole('button', { name: 'Register application' }),
    )
    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText(/Name/), 'Broken target')
    await user.type(
      within(dialog).getByLabelText(/Base URL/),
      'ftp://example.com',
    )
    await user.click(
      within(dialog).getByRole('button', {
        name: 'Register application',
      }),
    )

    expect(
      await within(dialog).findByText(
        'Enter an absolute http(s) URL, e.g. http://127.0.0.1:3000',
      ),
    ).toBeInTheDocument()
    expect(
      calls.filter((call) => call.init?.method === 'POST'),
    ).toHaveLength(0)
  })
})

describe('dashboard', () => {
  it('renders readiness checks and backend identity', async () => {
    stubFetch([
      { match: '/api/v1/health', body: makeHealth() },
      readinessRoute,
      { match: '/api/v1/applications', body: { items: [], total: 0 } },
    ])
    renderApp('/')

    expect(
      await screen.findByRole('heading', { name: 'Dashboard' }),
    ).toBeInTheDocument()
    expect(await screen.findByText('database')).toBeInTheDocument()
    expect(screen.getByText('not configured')).toBeInTheDocument()
    expect(screen.getByText('ai-testing-platform-backend')).toBeInTheDocument()
    expect(screen.getByText(/No applications registered/)).toBeInTheDocument()
  })
})
