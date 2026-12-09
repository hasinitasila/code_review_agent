import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { AgentTraceTab } from '../components/AgentTraceTab'
import { initialReviewState, reviewReducer } from '../lib/reviewReducer'

describe('Backend status recovery and skipped specialist trace status', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('recovers from disconnected to connected when backend comes up', async () => {
    vi.useFakeTimers()
    let backendUp = false

    vi.stubGlobal(
      'fetch',
      vi.fn(async (url) => {
        const target = String(url)
        if (!backendUp) {
          throw new TypeError('Failed to fetch')
        }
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
          return {
            ok: true,
            json: async () => [
              {
                id: 'buggy_app',
                display_name: 'Buggy Order App',
                filename: 'buggy_app.py',
                language: 'python',
                mode: 'code',
                description: 'Sample',
              },
            ],
          }
        }
        return { ok: false, status: 404, json: async () => ({}) }
      }),
    )

    render(<App />)
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Primary navigation' })).getByRole('link', { name: 'New review' }))

    await act(async () => {
      await vi.advanceTimersByTimeAsync(50)
    })
    expect(screen.getByText('Backend disconnected')).toBeInTheDocument()

    // Backend comes up, next 5s poll recovers connection, config, and samples
    backendUp = true
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000)
    })

    expect(screen.getByText('Backend connected')).toBeInTheDocument()
    expect(screen.getByText('Mock mode')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: /Buggy Order App/i })).toBeInTheDocument()
  })

  it('marks unplanned specialists as Skipped (not in plan) while keeping planned ones Waiting', () => {
    let state = reviewReducer(initialReviewState, { type: 'LIVE_START' })
    state = reviewReducer(state, {
      type: 'plan',
      payload: {
        id: 'p1',
        type: 'plan',
        agent: 'planner',
        message: 'Planned 2 specialists.',
        data: {
          specialists: ['bug', 'security'],
          chunk_indices: [0],
          reasons: [],
          reasoning: 'Only bug and security needed.',
        },
      },
    })

    expect(state.agents.bug.status).toBe('waiting')
    expect(state.agents.security.status).toBe('waiting')
    expect(state.agents.performance.status).toBe('skipped')
    expect(state.agents.style.status).toBe('skipped')

    render(<AgentTraceTab state={state} />)
    expect(screen.getAllByText('Skipped (not in plan)')).toHaveLength(2)
    expect(screen.getAllByText('Waiting').length).toBeGreaterThanOrEqual(2)
  })
})
