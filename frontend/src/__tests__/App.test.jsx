import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import {
  getEditorValue,
  isEditorDisabled,
  setEditorValue,
  waitForCodeMirrorReady,
} from './helpers/editorTestHelper'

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

function makeBasicFetchMock(extraHandler) {
  return vi.fn(async (url, init) => {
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
    if (extraHandler) {
      return extraHandler(target, init)
    }
    return { ok: false, status: 404, json: async () => ({}) }
  })
}

function makeReadableStream(chunks, signal) {
  const encoder = new TextEncoder()
  let index = 0
  return new ReadableStream({
    async pull(controller) {
      if (signal?.aborted) {
        controller.close()
        return
      }
      if (index >= chunks.length) {
        controller.close()
        return
      }
      const next = chunks[index]
      index += 1
      if (typeof next === 'function') {
        await next(controller, encoder)
      } else {
        controller.enqueue(encoder.encode(next))
      }
    },
  })
}

describe('App full UI states and live streaming', () => {
  let consoleErrorSpy
  let consoleWarnSpy

  beforeEach(() => {
    consoleErrorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    consoleWarnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})
    vi.stubGlobal('fetch', makeBasicFetchMock())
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

  // CodeMirror mounts and measures slowly in jsdom; this long test needs more than the 5s default.
  it('covers empty state, sample loading, Mock & Gemini fixture replays, filters, and line highlight', async () => {
    window.location.hash = '#/'
    render(<App />)

    expect(await screen.findByText('Backend connected')).toBeInTheDocument()
    expect(screen.getByText('Mock mode')).toBeInTheDocument()
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Primary navigation' })).getByRole('link', { name: 'New review' }))
    expect(screen.getByText('0 / 20,000 chars')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run review' })).toBeDisabled()

    await waitForCodeMirrorReady('Source code')
    const sampleSelect = screen.getByLabelText('Demo sample')
    fireEvent.change(sampleSelect, { target: { value: 'buggy_app' } })
    await waitFor(() => {
      expect(getEditorValue('Source code')).toBe(SAMPLE_DETAIL.content)
    })

    // Demo replay: Mock fixture
    vi.useFakeTimers()
    fireEvent.click(screen.getByRole('button', { name: 'Review configuration' }))
    fireEvent.change(screen.getByLabelText('Demo fixture'), {
      target: { value: 'mock' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Review configuration' }))
    fireEvent.change(screen.getByLabelText('Replay speed'), {
      target: { value: '2' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Review configuration' }))
    fireEvent.click(screen.getByRole('button', { name: 'Load demo result' }))
    expect(screen.getByText('Replay (recorded)')).toBeInTheDocument()

    await act(async () => {
      vi.advanceTimersByTime(10000)
    })

    // Help navigation, latest-review recovery, and footer safety note
    fireEvent.click(screen.getByRole('link', { name: 'Help' }))
    expect(screen.getByText('1. Prepare')).toBeInTheDocument()
    expect(screen.getByText('6. Validation')).toBeInTheDocument()
    expect(
      screen.getByText(/analyzed statically as untrusted data and is never executed/i),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByRole('link', { name: 'Dashboard' }))
    fireEvent.click(screen.getByRole('link', { name: 'View latest review' }))

    fireEvent.click(screen.getByRole('button', { name: 'Export ▾' }))
    expect(
      screen.getByRole('button', { name: 'Copy report as Markdown' }),
    ).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Download JSON' })).toBeEnabled()
    expect(screen.getAllByText('ruff').length).toBeGreaterThan(0)
    expect(screen.getAllByText('bandit').length).toBeGreaterThan(0)
    expect(screen.getAllByText('llm').length).toBeGreaterThan(0)

    fireEvent.click(screen.getByRole('button', { name: /Possible hardcoded password/i }))
    expect(document.querySelector('[data-highlighted-range="6-6"]')).toBeInTheDocument()
    expect(screen.getByText(/In context · show full file/i)).toBeInTheDocument()
    expect(screen.queryByText(/Source under review/)).not.toBeInTheDocument()

    // Filter findings
    fireEvent.click(screen.getByRole('button', { name: 'high' }))
    fireEvent.keyDown(window, { key: 'Escape' })
    fireEvent.click(screen.getByRole('button', { name: /Filters/i }))
    fireEvent.click(screen.getByRole('button', { name: 'security' }))
    fireEvent.change(screen.getByLabelText('Search findings'), {
      target: { value: 'SQL injection' },
    })
    expect(screen.getAllByRole('article')).toHaveLength(1)
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    expect(screen.getAllByRole('article')).toHaveLength(14)

    // Demo replay: Gemini (recorded)
    fireEvent.click(screen.getByRole('button', { name: 'Review configuration' }))
    fireEvent.change(screen.getByLabelText('Demo fixture'), {
      target: { value: 'gemini' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Review configuration' }))
    fireEvent.click(screen.getByRole('button', { name: 'Load demo result' }))
    await act(async () => {
      vi.advanceTimersByTime(25000)
    })
    fireEvent.click(screen.getByRole('button', { name: 'View agent trace' }))
    expect(screen.getByText(/1 warning/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Show details' }))
    expect(
      screen.getAllByText(/Gemini busy \(503\), retrying in 2s/i),
    ).toHaveLength(2)

    // Over-limit validation
    fireEvent.click(screen.getByRole('button', { name: 'Edit code & re-run' }))
    await act(async () => { await Promise.resolve() })
    expect(screen.getByLabelText('Source code')).toBeInTheDocument()
    setEditorValue('a'.repeat(20001), 'Source code')
    expect(
      screen.getByText(/exceeds the 20,000 character limit/i),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run review' })).toBeDisabled()
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Primary navigation' })).getByRole('link', { name: 'New review' }))
    expect(getEditorValue('Source code')).toBe('')
  }, 20000)

  it('streams live review events, shows unverified findings then final verified result', async () => {
    let releaseVerify
    const verifyGate = new Promise((resolve) => {
      releaseVerify = resolve
    })

    const fetchMock = makeBasicFetchMock(async (url, init) => {
      if (url.endsWith('/review/stream')) {
        const stream = makeReadableStream(
          [
            'event: started\ndata: {"id":"1","type":"started","agent":"orchestrator","message":"Starting"}\n\n',
            'event: finding\ndata: {"id":"2","type":"finding","agent":"security_specialist","message":"Found secret","data":{"id":"s1","category":"security","severity":"high","title":"Hardcoded secret","description":"Secret in code","line_start":2,"line_end":2,"suggestion":"Use env","fixed_code":null,"source":"llm"}}\n\n',
            async (controller, encoder) => {
              await verifyGate
              controller.enqueue(
                encoder.encode(
                  'event: verify\ndata: {"id":"3","type":"verify","agent":"verifier","message":"Verified","data":{"merged_count":1,"dropped_count":0,"remaining_count":1},"duration_ms":20}\n\n',
                ),
              )
              controller.enqueue(
                encoder.encode(
                  'event: done\ndata: {"id":"4","type":"done","agent":"orchestrator","message":"Done","duration_ms":50}\n\n',
                ),
              )
              controller.enqueue(
                encoder.encode(
                  'event: result\ndata: {"findings":[{"id":"finding-001","category":"security","severity":"high","title":"S105: Hardcoded secret","description":"Combined finding","line_start":2,"line_end":2,"suggestion":"Use env","fixed_code":null,"source":"ruff+llm"}],"summary":"Verified 1 issue.","counts_by_severity":{"high":1},"counts_by_category":{"security":1},"llm_calls_used":2,"tools_called":["run_ruff"],"duration_ms":50,"warnings":[],"degraded":false,"failed_agents":[]}\n\n',
                ),
              )
            },
          ],
          init?.signal,
        )
        return {
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'text/event-stream' }),
          body: stream,
        }
      }
      return { ok: false, status: 404, json: async () => ({}) }
    })
    vi.stubGlobal('fetch', fetchMock)

    window.location.hash = '#/'
    render(<App />)
    await screen.findByText('Backend connected')
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Primary navigation' })).getByRole('link', { name: 'New review' }))
    await waitForCodeMirrorReady('Source code')

    // Label resolves to editable CodeMirror element both before and during a running review
    expect(screen.getByLabelText('Source code')).toBeInTheDocument()

    setEditorValue(SAMPLE_DETAIL.content, 'Source code')
    fireEvent.click(screen.getByRole('button', { name: 'Run review' }))

    // Controls disabled while running, Stop visible, Live stream badge visible
    expect(await screen.findByRole('button', { name: 'Stop' })).toBeInTheDocument()
    expect(screen.getByText('Live stream')).toBeInTheDocument()
    expect(screen.getByLabelText('Demo sample')).toBeDisabled()
    expect(screen.getByLabelText('Source code')).toBeInTheDocument()
    expect(isEditorDisabled('Source code')).toBe(true)

    // Unverified finding appears in Findings tab while running
    fireEvent.click(screen.getByRole('tab', { name: /Findings/i }))
    expect(await screen.findByText('unverified')).toBeInTheDocument()
    expect(screen.getByText('Hardcoded secret')).toBeInTheDocument()

    // Let verifier + result finish
    releaseVerify()
    expect(
      await screen.findByText('S105: Hardcoded secret'),
    ).toBeInTheDocument()
    expect(screen.queryByText('unverified')).not.toBeInTheDocument()
    expect(
      screen.getByText(/Verifier merged 1 duplicate, dropped 0\./i),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Edit code & re-run' })).toBeInTheDocument()
  })

  // Long multi-scenario test; CodeMirror and history UI make it slower than the 5s default.
  it('handles Stop mid-run, 429 cooldown countdown, 4xx inline error, and network Retry', async () => {
    let abortableReject
    const fetchMock = makeBasicFetchMock(async (url, init) => {
      if (url.endsWith('/review/stream')) {
        const mode = JSON.parse(init.body).filename
        if (mode === '429.py') {
          return {
            ok: false,
            status: 429,
            headers: new Headers({ 'content-type': 'application/json' }),
            json: async () => ({
              detail: 'Please wait 2.0s before starting another review.',
            }),
          }
        }
        if (mode === '413.py') {
          return {
            ok: false,
            status: 413,
            headers: new Headers({ 'content-type': 'application/json' }),
            json: async () => ({ detail: 'Input exceeds MAX_CODE_CHARS limit.' }),
          }
        }
        if (mode === 'neterr.py') {
          throw new TypeError('Failed to fetch')
        }
        // Slow stream for Stop test
        const stream = makeReadableStream(
          [
            'event: started\ndata: {"id":"1","type":"started","agent":"orchestrator","message":"Starting"}\n\n',
            'event: finding\ndata: {"id":"2","type":"finding","agent":"bug_specialist","message":"Found bug","data":{"id":"b1","category":"bug","severity":"medium","title":"Live partial bug","description":"Keep me","line_start":1,"line_end":1,"suggestion":"Fix","fixed_code":null,"source":"llm"}}\n\n',
            () =>
              new Promise((_, reject) => {
                abortableReject = reject
                init.signal?.addEventListener('abort', () => {
                  const err = new Error('Aborted')
                  err.name = 'AbortError'
                  reject(err)
                })
              }),
          ],
          init?.signal,
        )
        return {
          ok: true,
          status: 200,
          headers: new Headers({ 'content-type': 'text/event-stream' }),
          body: stream,
        }
      }
      return { ok: false, status: 404, json: async () => ({}) }
    })
    vi.stubGlobal('fetch', fetchMock)

    window.location.hash = '#/'
    render(<App />)
    await screen.findByText('Backend connected')
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Primary navigation' })).getByRole('link', { name: 'New review' }))
    await waitForCodeMirrorReady('Source code')

    // 1. 413 inline error
    fireEvent.change(screen.getByLabelText('Filename'), {
      target: { value: '413.py' },
    })
    setEditorValue('x = 1\n', 'Source code')
    fireEvent.click(screen.getByRole('button', { name: 'Run review' }))
    expect(
      await screen.findByText(/Input exceeds MAX_CODE_CHARS limit/i),
    ).toBeInTheDocument()

    // 2. 429 cooldown countdown
    fireEvent.change(screen.getByLabelText('Filename'), {
      target: { value: '429.py' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Run review' }))
    expect(
      await screen.findByText(/Please wait 2\.0s before starting another review/i),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Wait \(2s\)/i })).toBeDisabled()
    await waitFor(
      () =>
        expect(
          screen.getByRole('button', { name: 'Run review' }),
        ).toBeEnabled(),
      { timeout: 3500 },
    )

    // 3. Network drop + Retry button
    fireEvent.change(screen.getByLabelText('Filename'), {
      target: { value: 'neterr.py' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Run review' }))
    expect(
      await screen.findByText(/Could not connect to the backend/i),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()

    // 4. Stop mid-run keeps findings received so far
    fireEvent.change(screen.getByLabelText('Filename'), {
      target: { value: 'stop.py' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Run review' }))
    expect(await screen.findByRole('button', { name: 'Stop' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /Findings/i }))
    expect(await screen.findByText('Live partial bug')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
    expect(await screen.findAllByText(/Review cancelled/i)).toHaveLength(1)
    expect(screen.getByText('Live partial bug')).toBeInTheDocument()
    void abortableReject
  }, 20000)
})
