import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { useReviewHistory } from '../hooks/useReviewHistory'
import { compareReviews } from '../lib/compareReviews'
import { waitForCodeMirrorReady } from './helpers/editorTestHelper'

const SAMPLE_LIST = [
  {
    id: 'buggy_app',
    display_name: 'Buggy Order App',
    filename: 'buggy_app.py',
    language: 'python',
    mode: 'code',
    description: 'Python sample',
  },
]

const SAVED_ITEMS = [
  {
    id: '11111111-1111-1111-1111-111111111111',
    created_at: '2026-12-08T10:00:00Z',
    filename: 'app.py',
    language: 'python',
    mode: 'code',
    code_hash: 'abc',
    stored_code: false,
    degraded: false,
    duration_ms: 120,
    model: 'mock-reviewer-v1',
    provider: 'mock',
    finding_count: 1,
    counts_by_severity: { high: 1 },
  },
]

const SAVED_DETAIL = {
  ...SAVED_ITEMS[0],
  code: null,
  result: {
    findings: [
      {
        id: 'f-saved-1',
        category: 'security',
        severity: 'high',
        title: 'Hardcoded secret',
        description: 'Secret in code',
        line_start: 2,
        line_end: 2,
        suggestion: 'Use env',
        fixed_code: null,
        source: 'llm',
      },
    ],
    summary: 'Saved summary.',
    counts_by_severity: { high: 1 },
    counts_by_category: { security: 1 },
    llm_calls_used: 2,
    tools_called: ['run_ruff'],
    duration_ms: 120,
    warnings: [],
    degraded: false,
    failed_agents: [],
  },
  trace: [
    {
      id: 'e1',
      timestamp: '2026-12-08T10:00:00Z',
      type: 'started',
      agent: 'orchestrator',
      message: 'Started',
    },
  ],
}

function HookHarness() {
  const { items, total, storeCode, fetchReviews, deleteReview } =
    useReviewHistory('')
  return (
    <div>
      <span data-testid="count">{items.length}</span>
      <span data-testid="total">{total}</span>
      <span data-testid="store-code">{String(storeCode)}</span>
      <button type="button" onClick={() => fetchReviews()}>
        Fetch
      </button>
      <button
        type="button"
        onClick={() => deleteReview(SAVED_ITEMS[0].id)}
      >
        DeleteFirst
      </button>
    </div>
  )
}

describe('Step 11 compareReviews, history hook, drawer, and read-only view', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('compares two reviews one-to-one by category, title overlap, and line proximity (ignoring IDs)', () => {
    const older = [
      {
        id: 'old-1',
        category: 'security',
        severity: 'high',
        title: 'SQL query built via f-string interpolation',
        line_start: 10,
        line_end: 10,
      },
      {
        id: 'old-2',
        category: 'bug',
        severity: 'medium',
        title: 'Bare except clause',
        line_start: 25,
        line_end: 25,
      },
    ]

    const newer = [
      {
        id: 'completely-different-id',
        category: 'security',
        severity: 'high',
        title: 'SQL query built with f-string interpolation',
        line_start: 12,
        line_end: 12,
      },
      {
        id: 'new-2',
        category: 'performance',
        severity: 'medium',
        title: 'Nested loop O(n^2)',
        line_start: 40,
        line_end: 42,
      },
    ]

    const diff = compareReviews(older, newer)
    expect(diff.unchanged).toHaveLength(1)
    expect(diff.unchanged[0].older.id).toBe('old-1')
    expect(diff.unchanged[0].newer.id).toBe('completely-different-id')
    expect(diff.resolved.map((f) => f.id)).toEqual(['old-2'])
    expect(diff.added.map((f) => f.id)).toEqual(['new-2'])
  })

  it('useReviewHistory fetches and deletes items', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url, init) => {
        const target = String(url)
        if (target.startsWith('/reviews?') && (!init || !init.method)) {
          return {
            ok: true,
            json: async () => ({ total: 1, limit: 15, offset: 0, items: SAVED_ITEMS }),
          }
        }
        if (target.includes(SAVED_ITEMS[0].id) && init?.method === 'DELETE') {
          return { ok: true, json: async () => ({ deleted: 1 }) }
        }
        return { ok: false, status: 404, json: async () => ({}) }
      }),
    )

    render(<HookHarness />)
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Fetch' }))
    })
    expect(screen.getByTestId('count')).toHaveTextContent('1')
    expect(screen.getByTestId('total')).toHaveTextContent('1')

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'DeleteFirst' }))
    })
    expect(screen.getByTestId('count')).toHaveTextContent('0')
  })

  // CodeMirror mounts and measures slowly in jsdom; this long test needs more than the 5s default.
  it('opens HistoryDrawer, supports Escape + focus return, delete confirmation, and read-only view', async () => {
    let deletedCalled = false
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url, init) => {
        const target = String(url)
        if (target.endsWith('/health')) {
          return { ok: true, json: async () => ({ status: 'ok' }) }
        }
        if (target.endsWith('/config/status')) {
          return {
            ok: true,
            json: async () => ({
              provider: 'mock',
              model: 'mock-reviewer-v1',
              mock_mode: true,
              max_code_chars: 20000,
            }),
          }
        }
        if (target.endsWith('/samples')) {
          return { ok: true, json: async () => SAMPLE_LIST }
        }
        if (target.endsWith('/settings/history')) {
          return { ok: true, json: async () => ({ store_code: false }) }
        }
        if (target.startsWith('/reviews?')) {
          return {
            ok: true,
            json: async () => ({
              total: deletedCalled ? 0 : 1,
              limit: 15,
              offset: 0,
              items: deletedCalled ? [] : SAVED_ITEMS,
            }),
          }
        }
        if (target.endsWith(SAVED_ITEMS[0].id) && init?.method === 'DELETE') {
          deletedCalled = true
          return { ok: true, json: async () => ({ deleted: 1 }) }
        }
        if (target.endsWith(SAVED_ITEMS[0].id)) {
          return { ok: true, json: async () => SAVED_DETAIL }
        }
        return { ok: false, status: 404, json: async () => ({}) }
      }),
    )

    render(<App />)
    await screen.findByText('Backend connected')
    await waitForCodeMirrorReady('Source code')

    const historyBtn = screen.getByRole('button', { name: 'History' })
    fireEvent.click(historyBtn)

    const dialog = await screen.findByRole('dialog', { name: 'Review history' })
    expect(dialog).toBeInTheDocument()
    expect(await screen.findByText('app.py')).toBeInTheDocument()

    // Escape closes and returns focus to History button
    fireEvent.keyDown(document, { key: 'Escape' })
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: 'Review history' })).not.toBeInTheDocument()
    })
    expect(document.activeElement).toBe(historyBtn)

    // Re-open and test Open saved review (read-only banner)
    fireEvent.click(historyBtn)
    await screen.findByText('app.py')
    fireEvent.click(screen.getByRole('button', { name: 'Open' }))

    expect(
      await screen.findByText(/Viewing saved review from/i),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/Source code was not stored for this review/i),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Back to live' })).toBeInTheDocument()

    // Exit read-only mode
    fireEvent.click(screen.getByRole('button', { name: 'Back to live' }))
    expect(
      screen.queryByText(/Viewing saved review from/i),
    ).not.toBeInTheDocument()

    // Re-open and test in-page delete confirmation
    fireEvent.click(historyBtn)
    await screen.findByText('app.py')
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete' }))
    await waitFor(() => {
      expect(screen.queryByText('app.py')).not.toBeInTheDocument()
    })
  }, 20000)
})
