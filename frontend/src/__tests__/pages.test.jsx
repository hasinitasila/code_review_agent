import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'

function makeFetchMock(overrides = {}) {
  return vi.fn(async (url) => {
    const target = String(url)
    for (const [pattern, handler] of Object.entries(overrides)) {
      if (target.includes(pattern)) {
        return typeof handler === 'function' ? handler(target) : handler
      }
    }
    if (target.endsWith('/health')) {
      return { ok: true, status: 200, json: async () => ({ status: 'ok' }) }
    }
    if (target.endsWith('/config/status')) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          provider: 'mock',
          model: 'mock-reviewer-v1',
          mock_mode: true,
          key_configured: false,
          max_code_chars: 20000,
          max_files_per_batch: 10,
          max_zip_bytes: 2000000,
          max_llm_calls_per_batch: 40,
          github_fetch_enabled: true,
        }),
      }
    }
    if (target.endsWith('/samples')) {
      return { ok: true, status: 200, json: async () => [] }
    }
    if (target.endsWith('/settings/history')) {
      return { ok: true, status: 200, json: async () => ({ store_code: true }) }
    }
    if (target.endsWith('/stats/summary')) {
      return {
        ok: true,
        status: 200,
        json: async () => ({
          total_runs: 0,
          findings_by_severity: {},
          findings_by_category: {},
          avg_duration_ms: 0,
        }),
      }
    }
    if (target.includes('/reviews?')) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ total: 0, limit: 5, offset: 0, items: [] }),
      }
    }
    return { ok: false, status: 404, json: async () => ({ detail: 'Not found' }) }
  })
}

describe('Routed pages', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    window.location.hash = '#/'
  })

  it('DashboardPage renders stats, CSS bars, and recent runs on success', async () => {
    vi.stubGlobal(
      'fetch',
      makeFetchMock({
        '/stats/summary': {
          ok: true,
          status: 200,
          json: async () => ({
            total_runs: 4,
            findings_by_severity: { critical: 1, high: 2, medium: 3, low: 1, info: 0 },
            avg_duration_ms: 1500,
          }),
        },
        '/reviews?limit=5': {
          ok: true,
          status: 200,
          json: async () => ({
            total: 2,
            limit: 5,
            offset: 0,
            items: [
              {
                id: 'run-1',
                created_at: '2026-12-09T00:00:00Z',
                filename: 'app.py',
                language: 'python',
                mode: 'code',
                degraded: false,
                duration_ms: 1200,
                finding_count: 3,
              },
              {
                id: 'run-2',
                created_at: '2026-12-09T00:05:00Z',
                filename: 'auth.js',
                language: 'javascript',
                mode: 'code',
                degraded: true,
                duration_ms: 800,
                finding_count: 1,
              },
            ],
          }),
        },
      }),
    )

    window.location.hash = '#/'
    render(<App />)

    expect(await screen.findByText('app.py')).toBeInTheDocument()
    expect(screen.getByText('Total reviews')).toBeInTheDocument()
    expect(screen.getByText('4')).toBeInTheDocument()
    expect(screen.getByText('7')).toBeInTheDocument()
    expect(screen.getByLabelText('Severity distribution')).toBeInTheDocument()
    expect(screen.getByText('complete')).toBeInTheDocument()
    expect(screen.getByText('degraded')).toBeInTheDocument()
    expect(within(screen.getByRole('region', { name: 'Dashboard' })).getByRole('link', { name: 'New review' })).toHaveAttribute('href', '#/new')
  })

  it('DashboardPage handles empty, error, and backend-offline states', async () => {
    vi.stubGlobal('fetch', makeFetchMock())
    window.location.hash = '#/'
    render(<App />)
    expect(await screen.findByText('No reviews recorded yet')).toBeInTheDocument()

    cleanup()
    vi.stubGlobal(
      'fetch',
      makeFetchMock({
        '/stats/summary': { ok: false, status: 500, json: async () => ({}) },
      }),
    )
    window.location.hash = '#/'
    render(<App />)
    expect(await screen.findByText(/Stats request failed/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()

    cleanup()
    vi.stubGlobal(
      'fetch',
      makeFetchMock({
        '/health': { ok: false, status: 503, json: async () => ({}) },
      }),
    )
    window.location.hash = '#/'
    render(<App />)
    expect(await screen.findByText(/Backend is offline/i)).toBeInTheDocument()
  })

  it('DashboardPage reports an HTML API response without throwing a JSON parse error', async () => {
    vi.stubGlobal(
      'fetch',
      makeFetchMock({
        '/stats/summary': {
          ok: true,
          status: 200,
          headers: { get: () => 'text/html' },
          json: async () => {
            throw new SyntaxError('Unexpected token <')
          },
        },
      }),
    )
    window.location.hash = '#/'
    render(<App />)

    expect(
      await screen.findByText(/returned an unexpected response/i),
    ).toBeInTheDocument()
    expect(screen.queryByText(/Unexpected token/i)).not.toBeInTheDocument()
  })

  it('NewReviewPage shows header configuration, validation message, and demo replay menu', async () => {
    vi.stubGlobal('fetch', makeFetchMock())
    window.location.hash = '#/new'
    render(<App />)

    expect(await screen.findByRole('button', { name: 'Review configuration' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Review configuration' }))
    expect(screen.getByText('mock-reviewer-v1')).toBeInTheDocument()
    expect(
      screen.getByText(/Enter code or pick a demo sample to enable review/i),
    ).toBeInTheDocument()
    expect(screen.getByText('Demo replay')).toBeInTheDocument()
  })

  it('legacy live review URL redirects to the unified New Review workspace', async () => {
    vi.stubGlobal('fetch', makeFetchMock())
    window.location.hash = '#/review/live'
    render(<App />)

    expect(await screen.findByRole('button', { name: 'Review configuration' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'New review' })).toHaveAttribute('href', '#/new')
    expect(screen.queryByRole('link', { name: 'Review' })).not.toBeInTheDocument()
    expect(screen.queryByText('Live Review Progress')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Review stages')).toBeInTheDocument()
  })

  it('HistoryPage handles empty, error, and SavedReviewPage error states', async () => {
    vi.stubGlobal('fetch', makeFetchMock())
    window.location.hash = '#/reviews'
    render(<App />)

    expect(await screen.findByText(/No saved reviews yet/i)).toBeInTheDocument()

    cleanup()
    vi.stubGlobal(
      'fetch',
      makeFetchMock({
        '/reviews?': { ok: false, status: 500, json: async () => ({}) },
      }),
    )
    window.location.hash = '#/reviews'
    render(<App />)
    expect(await screen.findByRole('alert')).toBeInTheDocument()

    cleanup()
    vi.stubGlobal('fetch', makeFetchMock())
    window.location.hash = '#/reviews/missing-id'
    render(<App />)
    await waitFor(() => {
      expect(screen.getByText('Could not load saved review')).toBeInTheDocument()
    })
  })

  it('SettingsPage shows read-only config, key_configured boolean, privacy toggle, and offline/error states', async () => {
    vi.stubGlobal(
      'fetch',
      makeFetchMock({
        '/config/status': {
          ok: true,
          status: 200,
          json: async () => ({
            provider: 'gemini',
            model: 'gemini-2.5-flash',
            mock_mode: false,
            key_configured: true,
            max_code_chars: 20000,
            max_files_per_batch: 10,
            max_zip_bytes: 2000000,
            max_llm_calls_per_batch: 40,
          }),
        },
      }),
    )
    window.location.hash = '#/settings'
    render(<App />)

    expect(await screen.findByText('gemini-2.5-flash')).toBeInTheDocument()
    expect(screen.getByText('Configured')).toBeInTheDocument()
    expect(screen.getByLabelText("Don't store my code")).toBeInTheDocument()

    cleanup()
    vi.stubGlobal(
      'fetch',
      makeFetchMock({
        '/settings/history': async () => ({
          ok: false,
          status: 500,
          json: async () => ({ detail: 'Settings update failed' }),
        }),
      }),
    )
    window.location.hash = '#/settings'
    render(<App />)
    const toggle = await screen.findByLabelText("Don't store my code")
    fireEvent.click(toggle)
    expect(await screen.findByRole('alert')).toBeInTheDocument()
  })

  it('HelpPage renders pipeline steps', async () => {
    vi.stubGlobal('fetch', makeFetchMock())
    window.location.hash = '#/help'
    render(<App />)

    expect(await screen.findByText('1. Prepare')).toBeInTheDocument()
    expect(screen.getByText('6. Validation')).toBeInTheDocument()
  })
})
