import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'

const SAMPLE_LIST = [
  {
    id: 'buggy_app',
    display_name: 'Buggy Order App',
    filename: 'buggy_app.py',
    language: 'python',
    mode: 'code',
    description: 'Python module with deliberate bugs and security issues.',
  },
  {
    id: 'sample_diff',
    display_name: 'Users Diff Patch',
    filename: 'sample_diff.patch',
    language: 'python',
    mode: 'diff',
    description: 'Unified diff adding vulnerabilities.',
  },
]

const SAMPLE_DETAIL = {
  ...SAMPLE_LIST[0],
  content:
    'import os\nADMIN_PASSWORD = "secret"\n\ndef f(x=[]):\n    return x\n',
}

describe('App full UI states', () => {
  let consoleErrorSpy
  let consoleWarnSpy

  beforeEach(() => {
    consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    consoleWarnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})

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
              key_configured: false,
              max_code_chars: 20000,
            }),
          }
        }
        if (target.endsWith('/samples')) {
          return { ok: true, json: async () => SAMPLE_LIST }
        }
        if (target.endsWith('/samples/buggy_app')) {
          return { ok: true, json: async () => SAMPLE_DETAIL }
        }
        return { ok: false, status: 404, json: async () => ({}) }
      }),
    )
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
    expect(consoleErrorSpy).not.toHaveBeenCalled()
    expect(consoleWarnSpy).not.toHaveBeenCalled()
    consoleErrorSpy.mockRestore()
    consoleWarnSpy.mockRestore()
  })

  it('covers empty state, sample loading, Mock & Gemini replays, filters, source tags, and line highlight', async () => {
    render(<App />)

    // 1. Empty state + backend/config badges + samples fetched
    expect(await screen.findByText('Backend connected')).toBeInTheDocument()
    expect(screen.getByText('Mock mode')).toBeInTheDocument()
    expect(screen.getByText('0 / 20,000 chars')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run review' })).toBeDisabled()
    expect(screen.getByText('No agent trace yet')).toBeInTheDocument()

    // 2. Load sample from /samples/{id}
    const sampleSelect = screen.getByLabelText('Demo sample')
    expect(sampleSelect).toHaveTextContent('Buggy Order App')
    fireEvent.change(sampleSelect, { target: { value: 'buggy_app' } })

    await waitFor(() => {
      expect(screen.getByLabelText('Source code')).toHaveValue(
        SAMPLE_DETAIL.content,
      )
    })
    expect(screen.getByLabelText('Filename')).toHaveValue('buggy_app.py')
    const runBtn = screen.getByRole('button', { name: 'Run review' })
    expect(runBtn).toBeEnabled()
    fireEvent.click(runBtn)
    expect(screen.getByText(/Live review is connected in Step 7/i)).toBeInTheDocument()

    // 3. Demo replay: Mock fixture
    vi.useFakeTimers()
    fireEvent.change(screen.getByLabelText('Demo fixture'), {
      target: { value: 'mock' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Load demo result' }))

    expect(screen.getByText('Demo replay (recorded)')).toBeInTheDocument()
    await act(async () => {
      vi.advanceTimersByTime(6000)
    })

    expect(screen.getByText(/Completed · 6 LLM calls/i)).toBeInTheDocument()

    // Switch to Findings tab -> 14 findings, split source tags, collapsible fix, line jump
    fireEvent.click(screen.getByRole('tab', { name: /Findings/i }))
    expect(screen.getByText('Total findings')).toBeInTheDocument()
    expect(screen.getAllByText('ruff').length).toBeGreaterThan(0)
    expect(screen.getAllByText('bandit').length).toBeGreaterThan(0)
    expect(screen.getAllByText('llm').length).toBeGreaterThan(0)

    const fixToggles = screen.getAllByRole('button', {
      name: /Suggested fix/i,
    })
    fireEvent.click(fixToggles[0])
    expect(screen.getByRole('button', { name: 'Copy' })).toBeInTheDocument()

    const lineJumpBtn = screen.getByRole('button', {
      name: /Highlight Line 2 in editor/i,
    })
    fireEvent.click(lineJumpBtn)
    expect(
      document.querySelectorAll('.highlight-line-active').length,
    ).toBeGreaterThan(0)

    // 4. Filter findings by severity, category, and search
    fireEvent.click(screen.getByRole('button', { name: 'high' }))
    fireEvent.click(screen.getByRole('button', { name: 'security' }))
    fireEvent.change(screen.getByLabelText('Search findings'), {
      target: { value: 'SQL injection' },
    })
    expect(screen.getAllByRole('article')).toHaveLength(1)
    fireEvent.click(screen.getByRole('button', { name: 'Reset filters' }))
    expect(screen.getAllByRole('article')).toHaveLength(14)

    // 5. Demo replay: Gemini (recorded) -> amber warning banner & bogus "0" filtered
    fireEvent.change(screen.getByLabelText('Demo fixture'), {
      target: { value: 'gemini' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Load demo result' }))
    await act(async () => {
      vi.advanceTimersByTime(8000)
    })

    expect(screen.getByText(/1 warning/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Show details' }))
    expect(
      screen.getAllByText(/Gemini busy \(503\), retrying in 2s/i),
    ).toHaveLength(2)
    expect(screen.queryByText(/^0:/)).not.toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /Findings/i }))
    expect(screen.getAllByRole('article')).toHaveLength(12)

    // 6. Over-limit disables Run review with inline message
    fireEvent.change(screen.getByLabelText('Source code'), {
      target: { value: 'a'.repeat(20001) },
    })
    expect(screen.getByText(/exceeds the 20,000 character limit/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run review' })).toBeDisabled()
  })
})
