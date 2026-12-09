import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { BatchResultsView } from '../components/BatchResultsView'
import { BatchSourcePanel } from '../components/BatchSourcePanel'
import { batchReducer, initialBatchState } from '../lib/batchReducer'
import { startBatchStream } from '../lib/batchStream'
import { computeRiskScore } from '../lib/riskScore'
import {
  getEditorValue,
  isEditorDisabled,
  waitForCodeMirrorReady,
} from './helpers/editorTestHelper'

function makeSseResponse(chunks) {
  const encoder = new TextEncoder()
  const stream = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk))
      }
      controller.close()
    },
  })
  return new Response(stream, {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream' },
  })
}

describe('batchReducer', () => {
  it('routes file_index events to per-file reviewState and tracks skipped/failed totals', () => {
    let state = batchReducer(initialBatchState, {
      type: 'BATCH_START',
      files: [
        { path: 'a.py', language: 'python', mode: 'code', content: 'x = 1' },
        { path: 'b.py', language: 'python', mode: 'code', content: 'y = 2' },
        { path: 'c.py', language: 'python', mode: 'code', content: 'z = 3' },
      ],
    })
    expect(state.status).toBe('running')
    expect(state.files).toHaveLength(3)

    state = batchReducer(state, {
      type: 'batch_started',
      payload: {
        limits: { max_llm_calls_per_batch: 40 },
        pre_skipped: [{ path: 'dist/bundle.min.js', reason: 'minified' }],
      },
    })
    expect(state.preSkipped).toHaveLength(1)

    state = batchReducer(state, {
      type: 'file_started',
      payload: { index: 0, path: 'a.py' },
    })
    expect(state.files[0].status).toBe('running')

    state = batchReducer(state, {
      type: 'plan',
      payload: {
        file_index: 0,
        path: 'a.py',
        agent: 'planner',
        data: {
          specialists: ['security'],
          reasoning: 'Security review',
        },
      },
    })
    expect(state.files[0].reviewState.plan.specialists).toEqual(['security'])

    state = batchReducer(state, {
      type: 'file_result',
      payload: {
        index: 0,
        path: 'a.py',
        result: {
          findings: [
            {
              id: 'f1',
              title: 'Hardcoded secret',
              severity: 'high',
              category: 'security',
              line_start: 1,
              line_end: 1,
              description: 'desc',
              suggestion: 'fix',
              source: 'llm',
            },
          ],
          summary: '1 issue',
          llm_calls_used: 3,
          degraded: false,
          degraded_reasons: [],
          duration_ms: 120,
        },
      },
    })
    expect(state.files[0].status).toBe('done')
    expect(state.files[0].result.findings).toHaveLength(1)

    state = batchReducer(state, {
      type: 'file_error',
      payload: { index: 2, path: 'c.py', message: 'Review failed' },
    })
    expect(state.files[2].status).toBe('failed')

    state = batchReducer(state, {
      type: 'batch_done',
      payload: {
        skipped_files: [{ path: 'b.py', reason: 'Batch LLM budget exhausted' }],
        llm_calls_used: 3,
        duration_ms: 200,
      },
    })
    expect(state.status).toBe('done')
    expect(state.files[1].status).toBe('skipped')
    expect(state.files[1].reason).toBe('Batch LLM budget exhausted')
    expect(state.batchDone.llm_calls_used).toBe(3)
  })
})

describe('startBatchStream', () => {
  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('parses batch SSE events and forwards AbortSignal to fetch', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      makeSseResponse([
        'event: batch_started\ndata: {"limits":{"max_llm_calls_per_batch":40}}\n\n',
        'event: file_started\ndata: {"index":0,"path":"app.py"}\n\n',
        'event: batch_done\ndata: {"skipped_files":[],"llm_calls_used":2,"duration_ms":50}\n\n',
      ]),
    )
    const controller = new AbortController()
    const events = []
    let activities = 0

    await startBatchStream({
      apiBaseUrl: '',
      files: [{ path: 'app.py', content: 'x = 1', language: 'python', mode: 'code' }],
      signal: controller.signal,
      onEvent: ({ event, data }) =>
        events.push({ eventType: event, payload: data }),
      onActivity: () => {
        activities += 1
      },
    })

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, options] = fetchSpy.mock.calls[0]
    expect(url).toBe('/review/batch/stream')
    expect(options.signal).toBe(controller.signal)
    expect(events.map((e) => e.eventType)).toEqual([
      'batch_started',
      'file_started',
      'batch_done',
    ])
    expect(events[1].payload.index).toBe(0)
    expect(activities).toBe(3)
  })
})

describe('BatchSourcePanel', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('uploads raw Zip bytes with Content-Type application/zip, handles errors, and enforces >20 LLM call confirmation', async () => {
    const onRunBatch = vi.fn()
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: 'Archive exceeds limit.' }), {
          status: 413,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            files: [
              {
                path: 'src/a.py',
                content: 'print(1)',
                language: 'python',
                mode: 'code',
              },
              {
                path: 'src/b.js',
                content: 'console.log(1)',
                language: 'javascript',
                mode: 'code',
              },
            ],
            skipped: [{ path: 'dist/app.min.js', reason: 'minified' }],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            file_count: 2,
            total_chars: 22,
            total_estimated_llm_calls: 24,
            estimated_seconds: 12,
            valid: true,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )

    render(
      <BatchSourcePanel
        sourceMode="zip"
        apiBaseUrl=""
        batchLimits={{
          maxFilesPerBatch: 10,
          maxZipBytes: 2000000,
          githubFetchEnabled: true,
        }}
        isRunning={false}
        cooldownSeconds={0}
        runError=""
        canRetry={false}
        onRunBatch={onRunBatch}
        onStopBatch={vi.fn()}
        onClearBatch={vi.fn()}
        onRetryBatch={vi.fn()}
      />,
    )

    const fileInput = screen.getByLabelText(/Upload \.zip archive/i)
    const zipFile = new File([new Uint8Array([80, 75, 3, 4])], 'repo.zip', {
      type: 'application/zip',
    })

    fireEvent.change(fileInput, { target: { files: [zipFile] } })
    expect(await screen.findByText('Archive exceeds limit.')).toBeTruthy()

    fireEvent.change(fileInput, { target: { files: [zipFile] } })
    expect(await screen.findByText('src/a.py')).toBeTruthy()
    expect(screen.getByText('dist/app.min.js')).toBeTruthy()

    const uploadCall = fetchSpy.mock.calls[1]
    expect(uploadCall[0]).toBe('/files/extract-zip')
    expect(uploadCall[1].headers['Content-Type']).toBe('application/zip')
    expect(uploadCall[1].body).toBe(zipFile)

    expect(await screen.findByText(/~24 LLM calls/)).toBeTruthy()
    const runBtn = screen.getByRole('button', { name: 'Run batch review' })
    expect(runBtn.disabled).toBe(true)

    const confirmBox = screen.getByRole('checkbox', {
      name: /This will use about 24 LLM calls of your quota/i,
    })
    fireEvent.click(confirmBox)
    expect(runBtn.disabled).toBe(false)

    fireEvent.click(runBtn)
    expect(onRunBatch).toHaveBeenCalledTimes(1)
    expect(onRunBatch.mock.calls[0][0]).toHaveLength(2)
  })

  it('fetches GitHub URL and populates files + estimate', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            source_type: 'pr',
            files: [
              {
                path: 'app.py',
                content: '@@ -1 +1 @@\n+x = 1',
                language: 'python',
                mode: 'diff',
              },
            ],
            skipped: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            file_count: 1,
            total_chars: 20,
            total_estimated_llm_calls: 4,
            estimated_seconds: 3,
            valid: true,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      )

    render(
      <BatchSourcePanel
        sourceMode="github"
        apiBaseUrl=""
        batchLimits={{
          maxFilesPerBatch: 10,
          maxZipBytes: 2000000,
          githubFetchEnabled: true,
        }}
        isRunning={false}
        cooldownSeconds={0}
        runError=""
        canRetry={false}
        onRunBatch={vi.fn()}
        onStopBatch={vi.fn()}
        onClearBatch={vi.fn()}
        onRetryBatch={vi.fn()}
      />,
    )

    fireEvent.change(screen.getByLabelText('Public GitHub PR or file URL'), {
      target: { value: 'https://github.com/owner/repo/pull/1' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Fetch' }))

    expect(await screen.findByText('app.py')).toBeTruthy()
    expect(await screen.findByText(/~4 LLM calls/)).toBeTruthy()
  })
})

describe('BatchResultsView', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('displays sorted file tree, switches file views, and shows combined risk + exports batch report', async () => {
    const f1 = {
      id: 'f1',
      title: 'SQL Injection',
      severity: 'critical',
      category: 'security',
      line_start: 2,
      line_end: 2,
      description: 'desc',
      suggestion: 'fix',
      source: 'llm',
    }
    const f2 = {
      id: 'f2',
      title: 'Unused import',
      severity: 'low',
      category: 'style',
      line_start: 1,
      line_end: 1,
      description: 'desc',
      suggestion: 'fix',
      source: 'static_analysis',
    }
    const expectedCombined = computeRiskScore([f1, f2])

    const batchState = {
      status: 'done',
      selectedFileIndex: 0,
      limits: { max_llm_calls_per_batch: 40 },
      preSkipped: [{ path: 'node_modules/x.js', reason: 'ignored_directory' }],
      batchDone: {
        skipped_files: [],
        failed_files: [],
        degraded_files: ['a_first.py'],
        llm_calls_used: 5,
        duration_ms: 400,
      },
      errorMessage: '',
      files: [
        {
          index: 0,
          path: 'z_last.py',
          language: 'python',
          mode: 'code',
          content: 'a = 1\n',
          status: 'done',
          reason: '',
          reviewState: { status: 'done', events: [], liveFindings: [f1] },
          result: {
            findings: [f1],
            summary: '1 critical',
            counts_by_severity: { critical: 1 },
            llm_calls_used: 3,
            degraded: false,
            degraded_reasons: [],
            duration_ms: 200,
          },
        },
        {
          index: 1,
          path: 'a_first.py',
          language: 'python',
          mode: 'code',
          content: 'import os\n',
          status: 'done',
          reason: '',
          reviewState: { status: 'done', events: [], liveFindings: [f2] },
          result: {
            findings: [f2],
            summary: '1 low',
            counts_by_severity: { low: 1 },
            llm_calls_used: 2,
            degraded: true,
            degraded_reasons: ['Quota fallback'],
            duration_ms: 200,
          },
        },
      ],
    }

    const onSelectFile = vi.fn()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response('# Batch Report\n', {
        status: 200,
        headers: { 'Content-Type': 'text/markdown' },
      }),
    )
    globalThis.URL.createObjectURL = vi.fn(() => 'blob:batch-report')
    globalThis.URL.revokeObjectURL = vi.fn()

    render(
      <BatchResultsView
        batchState={batchState}
        apiBaseUrl=""
        maxLlmCallsPerBatch={40}
        elapsedMs={400}
        idleSeconds={0}
        canRetry={false}
        onSelectFile={onSelectFile}
        onStopBatch={vi.fn()}
        onRetryBatch={vi.fn()}
        onJumpToLines={vi.fn()}
        highlightedRange={null}
      />,
    )

    const fileButtons = screen
      .getAllByRole('button')
      .filter((btn) => btn.classList.contains('batch-tree-item'))
    expect(fileButtons[0].textContent).toContain('a_first.py')
    expect(fileButtons[1].textContent).toContain('z_last.py')
    expect(fileButtons[1].getAttribute('aria-current')).toBe('true')

    fireEvent.click(fileButtons[0])
    expect(onSelectFile).toHaveBeenCalledWith(1)

    fireEvent.click(screen.getByRole('tab', { name: 'Batch summary' }))
    expect(
      screen.getByRole('img', {
        name: `Combined batch risk score ${expectedCombined.score} of 100`,
      }),
    ).toBeTruthy()
    expect(screen.getByText('node_modules/x.js')).toBeTruthy()

    fireEvent.click(screen.getByRole('button', { name: 'Download Markdown' }))
    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalledWith(
        '/reports/batch',
        expect.objectContaining({ method: 'POST' }),
      )
    })
  })
})

describe('App batch Stop integration', () => {
  beforeEach(() => {
    localStorage.clear()
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  // Long multi-scenario test; mounts CodeMirror via App.
  it('aborts an active batch stream when Stop is clicked', async () => {
    let abortSeen = false
    vi.spyOn(globalThis, 'fetch').mockImplementation((url, options) => {
      const target = String(url)
      if (target.endsWith('/health')) {
        return Promise.resolve(
          new Response(JSON.stringify({ status: 'ok', llm_mode: 'mock' }), {
            status: 200,
          }),
        )
      }
      if (target.endsWith('/config/status')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              provider: 'mock',
              model: 'mock-model',
              mock_mode: true,
              key_configured: false,
              max_code_chars: 15000,
              max_files_per_batch: 10,
              max_zip_bytes: 2000000,
              max_llm_calls_per_batch: 40,
              github_fetch_enabled: true,
            }),
            { status: 200 },
          ),
        )
      }
      if (target.endsWith('/samples')) {
        return Promise.resolve(new Response(JSON.stringify([]), { status: 200 }))
      }
      if (target.endsWith('/files/extract-zip')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              files: [
                {
                  path: 'app.py',
                  content: 'x = 1',
                  language: 'python',
                  mode: 'code',
                },
              ],
              skipped: [],
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          ),
        )
      }
      if (target.endsWith('/review/batch/estimate')) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              file_count: 1,
              total_chars: 5,
              total_estimated_llm_calls: 4,
              estimated_seconds: 3,
              valid: true,
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          ),
        )
      }
      if (target.endsWith('/review/batch/stream')) {
        const encoder = new TextEncoder()
        const stream = new ReadableStream({
          start(controller) {
            controller.enqueue(
              encoder.encode(
                'event: batch_started\ndata: {"limits":{"max_llm_calls_per_batch":40}}\n\n',
              ),
            )
            controller.enqueue(
              encoder.encode(
                'event: file_started\ndata: {"index":0,"path":"app.py"}\n\n',
              ),
            )
            options.signal?.addEventListener('abort', () => {
              abortSeen = true
              controller.error(new DOMException('Aborted', 'AbortError'))
            })
          },
        })
        return Promise.resolve(
          new Response(stream, {
            status: 200,
            headers: { 'Content-Type': 'text/event-stream' },
          }),
        )
      }
      return Promise.resolve(new Response('{}', { status: 200 }))
    })

    window.location.hash = '#/'
    render(<App />)
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Primary navigation' })).getByRole('link', { name: 'New review' }))
    await waitForCodeMirrorReady()

    fireEvent.click(screen.getByRole('button', { name: 'Zip upload' }))
    const zipFile = new File([new Uint8Array([80, 75, 3, 4])], 'repo.zip', {
      type: 'application/zip',
    })
    fireEvent.change(screen.getByLabelText(/Upload \.zip archive/i), {
      target: { files: [zipFile] },
    })

    expect(await screen.findByText('app.py')).toBeTruthy()
    const runBtn = await screen.findByRole('button', {
      name: 'Run batch review',
    })
    await waitFor(() => expect(runBtn.disabled).toBe(false))

    fireEvent.click(runBtn)
    await waitForCodeMirrorReady('Source code')
    expect(getEditorValue('Source code')).toBe('x = 1')
    expect(isEditorDisabled('Source code')).toBe(true)

    const stopBtn = await screen.findByRole('button', { name: 'Stop' })

    await act(async () => {
      fireEvent.click(stopBtn)
    })

    await waitFor(() => expect(abortSeen).toBe(true))
    expect(await screen.findByText(/cancelled/i)).toBeTruthy()
  }, 20000)
})
