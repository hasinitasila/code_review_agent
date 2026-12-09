import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { AgentTraceTab } from '../components/AgentTraceTab'
import { initialReviewState, reviewReducer } from '../lib/reviewReducer'

describe('Step 12 multi-language UI and trace', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('includes Auto-detect in language select', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url) => {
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
          return { ok: true, json: async () => [] }
        }
        return { ok: false, status: 404, json: async () => ({}) }
      }),
    )

    render(<App />)
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Primary navigation' })).getByRole('link', { name: 'New review' }))
    await screen.findByText('Backend connected')
    expect(screen.getByRole('option', { name: 'Auto-detect' })).toHaveValue('auto')
  })

  it('renders detected language and analyzer ran/skipped statuses in AgentTraceTab', () => {
    let state = reviewReducer(initialReviewState, { type: 'LIVE_START' })
    state = reviewReducer(state, {
      type: 'thinking',
      payload: {
        id: 't1',
        type: 'thinking',
        agent: 'orchestrator',
        message: 'Detected language: typescript',
        data: { detected_language: 'typescript' },
      },
    })
    state = reviewReducer(state, {
      type: 'tool_result',
      payload: {
        id: 'r1',
        type: 'tool_result',
        agent: 'orchestrator',
        message: 'Tool run_eslint skipped',
        data: {
          tool: 'run_eslint',
          ok: false,
          analyzer: 'eslint',
          status: 'skipped',
          reason: 'ESLint not available',
        },
      },
    })

    render(<AgentTraceTab state={state} />)
    expect(screen.getByText('Language: typescript')).toBeInTheDocument()
    expect(
      screen.getByText(/eslint: skipped \(ESLint not available\)/i),
    ).toBeInTheDocument()
  })
})
