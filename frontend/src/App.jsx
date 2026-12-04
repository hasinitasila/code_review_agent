import { useEffect, useReducer, useRef, useState } from 'react'
import './App.css'
import { AgentTraceTab } from './components/AgentTraceTab'
import { CodeInputPanel } from './components/CodeInputPanel'
import { FindingsTab } from './components/FindingsTab'
import { Header } from './components/Header'
import { HowItWorks } from './components/HowItWorks'
import { AVAILABLE_FIXTURES } from './fixtures'
import { initialReviewState, reviewReducer } from './lib/reviewReducer'
import { startReviewStream, StreamHttpError } from './lib/reviewStream'
import { parseSseText } from './lib/sseParser'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''
const DEFAULT_MAX_CODE_CHARS = 20000
const MAX_REPLAY_GAP_MS = 1500
const MIN_REPLAY_GAP_MS = 25

function computeReplayDelayMs(prevEvt, nextEvt, speedMultiplier) {
  const prevRaw = prevEvt?.data?.timestamp
  const nextRaw = nextEvt?.data?.timestamp
  let gap = 90
  if (prevRaw && nextRaw) {
    const prevMs = Date.parse(prevRaw)
    const nextMs = Date.parse(nextRaw)
    if (!Number.isNaN(prevMs) && !Number.isNaN(nextMs)) {
      gap = Math.min(Math.max(nextMs - prevMs, MIN_REPLAY_GAP_MS), MAX_REPLAY_GAP_MS)
    }
  }
  const speed = speedMultiplier === 2 ? 2 : 1
  return Math.max(15, Math.round(gap / speed))
}

function parseCooldownSeconds(detail) {
  const match = String(detail || '').match(/(\d+(?:\.\d+)?)\s*s/i)
  if (match) {
    return Math.max(1, Math.ceil(Number(match[1])))
  }
  return 3
}

function formatElapsed(ms) {
  if (typeof ms !== 'number' || ms < 0) {
    return '0.0s'
  }
  return `${(ms / 1000).toFixed(1)}s`
}

function App() {
  const [backendStatus, setBackendStatus] = useState('checking')
  const [llmMode, setLlmMode] = useState(null)
  const [modelName, setModelName] = useState('')
  const [maxCodeChars, setMaxCodeChars] = useState(DEFAULT_MAX_CODE_CHARS)

  const [samples, setSamples] = useState([])
  const [samplesLoading, setSamplesLoading] = useState(true)
  const [samplesError, setSamplesError] = useState(null)
  const [selectedSampleId, setSelectedSampleId] = useState('')
  const [sampleContentLoading, setSampleContentLoading] = useState(false)

  const [code, setCode] = useState('')
  const [filename, setFilename] = useState('snippet.py')
  const [language, setLanguage] = useState('python')
  const [mode, setMode] = useState('code')
  const [highlightedRange, setHighlightedRange] = useState(null)

  const [runError, setRunError] = useState('')
  const [canRetry, setCanRetry] = useState(false)
  const [cooldownSeconds, setCooldownSeconds] = useState(0)

  const [activeTab, setActiveTab] = useState('trace')
  const [selectedFixtureId, setSelectedFixtureId] = useState(
    AVAILABLE_FIXTURES[0]?.id || '',
  )
  const [replaySpeed, setReplaySpeed] = useState(1)
  const [reviewState, dispatch] = useReducer(reviewReducer, initialReviewState)

  const [elapsedMs, setElapsedMs] = useState(0)
  const [idleSeconds, setIdleSeconds] = useState(0)
  const [runSeq, setRunSeq] = useState(0)

  const replayTimerRef = useRef(null)
  const abortControllerRef = useRef(null)
  const startedAtRef = useRef(null)
  const lastActivityRef = useRef(null)

  function stopReplayTimer() {
    if (replayTimerRef.current !== null) {
      clearTimeout(replayTimerRef.current)
      replayTimerRef.current = null
    }
  }

  useEffect(() => {
    let cancelled = false

    async function loadInitialData() {
      try {
        const healthRes = await fetch(`${API_BASE_URL}/health`)
        if (!healthRes.ok) {
          throw new Error(`HTTP ${healthRes.status}`)
        }
        const healthData = await healthRes.json()
        const isConnected = healthData?.status === 'ok'
        if (!cancelled) {
          setBackendStatus(isConnected ? 'connected' : 'disconnected')
        }

        if (isConnected) {
          const [configRes, samplesRes] = await Promise.all([
            fetch(`${API_BASE_URL}/config/status`),
            fetch(`${API_BASE_URL}/samples`),
          ])

          if (configRes.ok && !cancelled) {
            const cfg = await configRes.json()
            setLlmMode(cfg.mock_mode ? 'mock' : 'live')
            setModelName(cfg.model || '')
            if (typeof cfg.max_code_chars === 'number') {
              setMaxCodeChars(cfg.max_code_chars)
            }
          }

          if (samplesRes.ok && !cancelled) {
            const list = await samplesRes.json()
            setSamples(Array.isArray(list) ? list : [])
            setSamplesError(null)
          } else if (!cancelled) {
            setSamplesError('Could not load demo samples from the backend.')
          }
        } else if (!cancelled) {
          setSamplesError('Backend is disconnected; demo samples unavailable.')
        }
      } catch {
        if (!cancelled) {
          setBackendStatus('disconnected')
          setLlmMode(null)
          setSamplesError('Could not connect to backend to load samples.')
        }
      } finally {
        if (!cancelled) {
          setSamplesLoading(false)
        }
      }
    }

    loadInitialData()
    return () => {
      cancelled = true
      stopReplayTimer()
      if (abortControllerRef.current) {
        abortControllerRef.current.abort()
      }
    }
  }, [])

  // Live elapsed timer & stale-activity tracker while running
  useEffect(() => {
    if (reviewState.status !== 'running') {
      return undefined
    }
    const timer = setInterval(() => {
      const now = Date.now()
      if (startedAtRef.current !== null) {
        setElapsedMs(now - startedAtRef.current)
      }
      if (lastActivityRef.current !== null) {
        setIdleSeconds(Math.floor((now - lastActivityRef.current) / 1000))
      }
    }, 250)
    return () => clearInterval(timer)
  }, [reviewState.status])

  // 429 cooldown countdown timer
  useEffect(() => {
    if (cooldownSeconds <= 0) {
      return undefined
    }
    const timer = setTimeout(() => {
      setCooldownSeconds((prev) => Math.max(0, prev - 1))
    }, 1000)
    return () => clearTimeout(timer)
  }, [cooldownSeconds])

  async function handleSelectSample(sampleId) {
    setSelectedSampleId(sampleId)
    setHighlightedRange(null)
    setRunError('')
    setCanRetry(false)
    if (!sampleId) {
      return
    }

    setSampleContentLoading(true)
    setSamplesError(null)
    try {
      const res = await fetch(
        `${API_BASE_URL}/samples/${encodeURIComponent(sampleId)}`,
      )
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`)
      }
      const detail = await res.json()
      setCode(detail.content || '')
      setFilename(detail.filename || 'snippet.py')
      setLanguage(detail.language || 'python')
      setMode(detail.mode === 'diff' ? 'diff' : 'code')
    } catch {
      setSamplesError(`Failed to load sample "${sampleId}".`)
    } finally {
      setSampleContentLoading(false)
    }
  }

  function handleClear() {
    if (reviewState.status === 'running') {
      return
    }
    stopReplayTimer()
    setSelectedSampleId('')
    setCode('')
    setFilename('snippet.py')
    setLanguage('python')
    setMode('code')
    setHighlightedRange(null)
    setRunError('')
    setCanRetry(false)
    setElapsedMs(0)
    setIdleSeconds(0)
    dispatch({ type: 'RESET' })
  }

  async function handleRunReview() {
    if (reviewState.status === 'running') {
      return
    }
    stopReplayTimer()
    setHighlightedRange(null)
    setRunError('')
    setCanRetry(false)
    setActiveTab('trace')

    const controller = new AbortController()
    abortControllerRef.current = controller
    const now = Date.now()
    startedAtRef.current = now
    lastActivityRef.current = now
    setElapsedMs(0)
    setIdleSeconds(0)
    setRunSeq((n) => n + 1)

    dispatch({ type: 'LIVE_START', sourceLabel: 'Live stream' })

    let receivedAnyEvent = false

    try {
      await startReviewStream({
        apiBaseUrl: API_BASE_URL,
        request: {
          code,
          filename: filename.trim() || 'snippet.py',
          language,
          mode,
        },
        signal: controller.signal,
        onActivity: () => {
          lastActivityRef.current = Date.now()
          setIdleSeconds(0)
        },
        onEvent: (evt) => {
          receivedAnyEvent = true
          dispatch({ type: evt.event, payload: evt.data })
        },
      })
      if (startedAtRef.current !== null) {
        setElapsedMs(Date.now() - startedAtRef.current)
      }
    } catch (err) {
      if (err?.name === 'AbortError' || controller.signal.aborted) {
        dispatch({ type: 'CANCEL_REVIEW' })
      } else if (err instanceof StreamHttpError) {
        if (!receivedAnyEvent) {
          dispatch({ type: 'RESET' })
        }
        if (err.status === 429) {
          const waitSecs = parseCooldownSeconds(err.message)
          setCooldownSeconds(waitSecs)
          setRunError(
            `${err.message} You can run again in ${waitSecs}s.`,
          )
        } else {
          setRunError(err.message)
        }
      } else {
        const message =
          err?.message ||
          'Network error or backend unreachable while running the review.'
        setCanRetry(true)
        if (receivedAnyEvent) {
          dispatch({ type: 'CONNECTION_ERROR', message })
        } else {
          dispatch({ type: 'RESET' })
          setRunError(
            `Could not connect to the backend (${message}). Check that the server is running and retry.`,
          )
        }
      }
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null
      }
    }
  }

  function handleStopReview() {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
    }
  }

  function handleLoadDemoResult() {
    if (reviewState.status === 'running') {
      return
    }
    const fixture = AVAILABLE_FIXTURES.find((f) => f.id === selectedFixtureId)
    if (!fixture) {
      return
    }

    stopReplayTimer()
    setHighlightedRange(null)
    setRunError('')
    setCanRetry(false)
    setActiveTab('trace')
    startedAtRef.current = Date.now()
    lastActivityRef.current = Date.now()
    setElapsedMs(0)
    setIdleSeconds(0)
    setRunSeq((n) => n + 1)

    const parsedEvents = parseSseText(fixture.rawText)
    dispatch({
      type: 'REPLAY_START',
      sourceLabel: 'Replay (recorded)',
    })

    let idx = 0
    function stepNext() {
      if (idx >= parsedEvents.length) {
        replayTimerRef.current = null
        return
      }
      const evt = parsedEvents[idx]
      idx += 1
      lastActivityRef.current = Date.now()
      dispatch({ type: evt.event, payload: evt.data })
      if (idx >= parsedEvents.length) {
        replayTimerRef.current = null
        return
      }
      const nextEvt = parsedEvents[idx]
      const delayMs = computeReplayDelayMs(evt, nextEvt, replaySpeed)
      replayTimerRef.current = setTimeout(stepNext, delayMs)
    }

    replayTimerRef.current = setTimeout(stepNext, 30)
  }

  function handleJumpToLines(lineStart, lineEnd) {
    if (!lineStart) {
      return
    }
    setHighlightedRange({
      start: lineStart,
      end: lineEnd || lineStart,
    })
  }

  const isRunning = reviewState.status === 'running'
  const findingsCount =
    reviewState.result?.findings?.length ?? reviewState.liveFindings.length
  const totalDurationMs = reviewState.result?.duration_ms ?? elapsedMs

  return (
    <div className="app-shell">
      <Header
        backendStatus={backendStatus}
        llmMode={llmMode}
        modelName={modelName}
      />

      <HowItWorks />

      <main className="workspace-grid">
        <CodeInputPanel
          code={code}
          onCodeChange={(next) => {
            setCode(next)
            setHighlightedRange(null)
            setRunError('')
          }}
          filename={filename}
          onFilenameChange={setFilename}
          language={language}
          onLanguageChange={setLanguage}
          mode={mode}
          onModeChange={setMode}
          maxCodeChars={maxCodeChars}
          samples={samples}
          selectedSampleId={selectedSampleId}
          onSelectSample={handleSelectSample}
          samplesLoading={samplesLoading}
          samplesError={samplesError}
          sampleContentLoading={sampleContentLoading}
          highlightedRange={highlightedRange}
          isRunning={isRunning}
          cooldownSeconds={cooldownSeconds}
          runError={runError}
          canRetry={canRetry}
          onClear={handleClear}
          onRunReviewClick={handleRunReview}
          onStopClick={handleStopReview}
          onRetryClick={handleRunReview}
        />

        <section className="panel results-panel" aria-label="Review results">
          <div className="results-toolbar">
            <div className="tabs-bar" role="tablist" aria-label="Result views">
              <button
                type="button"
                role="tab"
                id="tab-trace"
                aria-selected={activeTab === 'trace'}
                aria-controls="panel-trace"
                className={`tab-btn ${activeTab === 'trace' ? 'active' : ''}`}
                onClick={() => setActiveTab('trace')}
              >
                Agent trace
                {reviewState.events.length > 0 && (
                  <span className="tab-count">{reviewState.events.length}</span>
                )}
              </button>
              <button
                type="button"
                role="tab"
                id="tab-findings"
                aria-selected={activeTab === 'findings'}
                aria-controls="panel-findings"
                className={`tab-btn ${activeTab === 'findings' ? 'active' : ''}`}
                onClick={() => setActiveTab('findings')}
              >
                Findings
                {findingsCount > 0 && (
                  <span className="tab-count">{findingsCount}</span>
                )}
              </button>
            </div>

            {AVAILABLE_FIXTURES.length > 0 && (
              <div className="demo-controls">
                <select
                  className="select-input demo-select"
                  aria-label="Demo fixture"
                  value={selectedFixtureId}
                  disabled={isRunning}
                  onChange={(e) => setSelectedFixtureId(e.target.value)}
                >
                  {AVAILABLE_FIXTURES.map((fixture) => (
                    <option key={fixture.id} value={fixture.id}>
                      {fixture.label}
                    </option>
                  ))}
                </select>
                <select
                  className="select-input speed-select"
                  aria-label="Replay speed"
                  value={replaySpeed}
                  disabled={isRunning}
                  onChange={(e) => setReplaySpeed(Number(e.target.value))}
                >
                  <option value={1}>1x</option>
                  <option value={2}>2x</option>
                </select>
                <button
                  type="button"
                  className="btn-secondary btn-compact"
                  disabled={isRunning}
                  onClick={handleLoadDemoResult}
                >
                  Load demo result
                </button>
              </div>
            )}
          </div>

          {reviewState.status !== 'idle' && reviewState.sourceLabel && (
            <div className="replay-status-bar">
              <span
                className={`tag ${
                  reviewState.sourceLabel === 'Live stream'
                    ? 'tag-live'
                    : 'tag-demo'
                }`}
              >
                {reviewState.sourceLabel}
              </span>
              <span className="replay-status-meta">
                {reviewState.status === 'running'
                  ? `Running · ${formatElapsed(elapsedMs)}`
                  : reviewState.status === 'done'
                    ? `Completed in ${formatElapsed(totalDurationMs)} · ${
                        reviewState.result?.llm_calls_used ?? 0
                      } LLM calls`
                    : reviewState.status === 'cancelled'
                      ? `Review cancelled · ${formatElapsed(elapsedMs)}`
                      : `Stopped with error · ${formatElapsed(elapsedMs)}`}
              </span>
            </div>
          )}

          <div className="results-body">
            {activeTab === 'trace' ? (
              <div
                id="panel-trace"
                role="tabpanel"
                aria-labelledby="tab-trace"
              >
                <AgentTraceTab
                  key={runSeq}
                  state={reviewState}
                  idleSeconds={idleSeconds}
                  canRetry={canRetry}
                  onStopClick={handleStopReview}
                  onRetryClick={handleRunReview}
                />
              </div>
            ) : (
              <div
                id="panel-findings"
                role="tabpanel"
                aria-labelledby="tab-findings"
              >
                <FindingsTab
                  state={reviewState}
                  filename={filename}
                  highlightedRange={highlightedRange}
                  onJumpToLines={handleJumpToLines}
                />
              </div>
            )}
          </div>
        </section>
      </main>

      <footer className="app-footer">
        Safety: Submitted code is analyzed statically as untrusted data and is
        never executed.
      </footer>
    </div>
  )
}

export default App
