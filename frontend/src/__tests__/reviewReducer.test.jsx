import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AgentTraceTab } from '../components/AgentTraceTab'
import { FindingsTab } from '../components/FindingsTab'
import { AVAILABLE_FIXTURES } from '../fixtures'
import { buildMarkdownReport } from '../lib/exportReport'
import {
  initialReviewState,
  reviewReducer,
  splitSourceTags,
} from '../lib/reviewReducer'
import { parseSseText } from '../lib/sseParser'

function replayAll(rawText) {
  let state = reviewReducer(initialReviewState, {
    type: 'REPLAY_START',
    sourceLabel: 'Demo replay (recorded)',
  })
  for (const evt of parseSseText(rawText)) {
    state = reviewReducer(state, { type: evt.event, payload: evt.data })
  }
  return state
}

describe('reviewReducer and UI rendering', () => {
  afterEach(() => {
    cleanup()
  })

  it('filters bogus plan targets like "0" and keeps warning from Gemini fixture', () => {
    const geminiFixture = AVAILABLE_FIXTURES.find((f) => f.id === 'gemini')
    expect(geminiFixture).toBeDefined()

    const state = replayAll(geminiFixture.rawText)
    expect(state.status).toBe('done')
    expect(state.plan).not.toBeNull()
    const targets = state.plan.reasons.map((r) => r.target)
    expect(targets).toEqual(['bug', 'security', 'performance', 'style'])
    expect(targets).not.toContain('0')

    expect(state.warnings).toHaveLength(1)
    expect(state.warnings[0].message).toContain('Gemini busy (503)')
    expect(state.result.degraded).toBe(false)

    render(<AgentTraceTab state={state} />)
    expect(screen.getByText(/1 warning/i)).toBeInTheDocument()
    expect(screen.queryByText(/^0:/)).not.toBeInTheDocument()
  })

  it('renders Partial review banner for a synthetic degraded result and splits source tags', () => {
    let state = reviewReducer(initialReviewState, {
      type: 'REPLAY_START',
      sourceLabel: 'Demo replay (recorded)',
    })
    state = reviewReducer(state, {
      type: 'result',
      payload: {
        findings: [
          {
            id: 'finding-001',
            category: 'security',
            severity: 'high',
            title: 'S608: SQL injection',
            description: 'Unsanitized SQL query.',
            line_start: 16,
            line_end: 16,
            suggestion: 'Use parameterized queries.',
            fixed_code: null,
            source: 'ruff+bandit+llm+custom_tool',
          },
        ],
        summary:
          'Partial review: security, performance and style agents did not complete. Static analysis findings are still included.',
        counts_by_severity: { high: 1 },
        counts_by_category: { security: 1 },
        llm_calls_used: 3,
        tools_called: ['run_ruff', 'run_bandit'],
        duration_ms: 1200,
        warnings: ['security_specialist failed'],
        degraded: true,
        failed_agents: ['security', 'performance', 'style'],
      },
    })

    expect(state.agents.security.status).toBe('failed')
    expect(state.agents.performance.status).toBe('failed')
    expect(state.agents.style.status).toBe('failed')
    expect(splitSourceTags('ruff+bandit+llm+custom_tool')).toEqual([
      'ruff',
      'bandit',
      'llm',
      'custom_tool',
    ])

    render(
      <FindingsTab
        state={state}
        highlightedRange={null}
        onJumpToLines={vi.fn()}
      />,
    )

    expect(screen.getByRole('alert')).toHaveTextContent(/Partial review/i)
    expect(screen.getByRole('alert')).toHaveTextContent(
      /security, performance, style/i,
    )
    expect(screen.getByText('ruff')).toBeInTheDocument()
    expect(screen.getByText('bandit')).toBeInTheDocument()
    expect(screen.getByText('llm')).toBeInTheDocument()
    expect(screen.getByText('custom_tool')).toBeInTheDocument()
  })

  it('loads the recorded degraded fixture and renders Partial review banner from it', () => {
    const degradedFixture = AVAILABLE_FIXTURES.find((f) => f.id === 'degraded')
    expect(degradedFixture).toBeDefined()
    expect(degradedFixture.label).toBe('Degraded (recorded)')

    const state = replayAll(degradedFixture.rawText)
    expect(state.status).toBe('done')
    expect(state.result.degraded).toBe(true)
    expect(state.result.failed_agents).toEqual(['security', 'style'])
    expect(state.agents.security.status).toBe('failed')
    expect(state.agents.style.status).toBe('failed')

    render(
      <FindingsTab
        state={state}
        highlightedRange={null}
        onJumpToLines={vi.fn()}
      />,
    )

    expect(screen.getByRole('alert')).toHaveTextContent(/Partial review/i)
    expect(screen.getByRole('alert')).toHaveTextContent(/security, style/i)
    fireEvent.click(screen.getByRole('button', { name: 'Export ▾' }))
    expect(
      screen.getByRole('button', { name: 'Copy report as Markdown' }),
    ).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Download JSON' })).toBeEnabled()

    const md = buildMarkdownReport({
      filename: 'buggy_app.py',
      result: state.result,
      findings: state.result.findings,
    })
    expect(md).toContain('Partial review (degraded)')
    expect(md).toContain('security, style')
    expect(md).toContain('buggy_app.py')
  })

  it('disables export buttons when there are no findings', () => {
    let state = reviewReducer(initialReviewState, {
      type: 'REPLAY_START',
      sourceLabel: 'Replay (recorded)',
    })
    state = reviewReducer(state, {
      type: 'result',
      payload: {
        findings: [],
        summary: 'Clean file.',
        counts_by_severity: {},
        counts_by_category: {},
        degraded: false,
        failed_agents: [],
      },
    })

    render(
      <FindingsTab
        state={state}
        filename="clean_app.py"
        highlightedRange={null}
        onJumpToLines={vi.fn()}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Export ▾' }))
    expect(
      screen.getByRole('button', { name: 'Copy report as Markdown' }),
    ).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Download JSON' })).toBeDisabled()
  })

  it('handles interleaved events from parallel specialists without mixing agent state', () => {
    let state = reviewReducer(initialReviewState, { type: 'LIVE_START' })
    const interleaved = [
      { type: 'agent_start', payload: { id: '1', type: 'agent_start', agent: 'bug_specialist', message: 'Bug start' } },
      { type: 'agent_start', payload: { id: '2', type: 'agent_start', agent: 'security_specialist', message: 'Sec start' } },
      {
        type: 'finding',
        payload: {
          id: '3',
          type: 'finding',
          agent: 'security_specialist',
          message: 'Sec finding',
          data: { id: 's1', category: 'security', severity: 'high', title: 'XSS', description: 'd', line_start: 2, line_end: 2, suggestion: 's', source: 'llm' },
        },
      },
      {
        type: 'finding',
        payload: {
          id: '4',
          type: 'finding',
          agent: 'bug_specialist',
          message: 'Bug finding',
          data: { id: 'b1', category: 'bug', severity: 'medium', title: 'Bare except', description: 'd', line_start: 5, line_end: 5, suggestion: 's', source: 'llm' },
        },
      },
      { type: 'agent_done', payload: { id: '5', type: 'agent_done', agent: 'security_specialist', message: 'Sec done', data: { findings_count: 1 }, duration_ms: 15 } },
      { type: 'agent_done', payload: { id: '6', type: 'agent_done', agent: 'bug_specialist', message: 'Bug done', data: { findings_count: 1 }, duration_ms: 20 } },
    ]

    for (const action of interleaved) {
      state = reviewReducer(state, action)
    }

    expect(state.agents.bug.status).toBe('done')
    expect(state.agents.bug.findingCount).toBe(1)
    expect(state.agents.bug.events).toHaveLength(3)
    expect(state.agents.security.status).toBe('done')
    expect(state.agents.security.findingCount).toBe(1)
    expect(state.agents.security.events).toHaveLength(3)
    expect(state.liveFindings).toHaveLength(2)
  })
})
