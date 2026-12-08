import { useCallback, useRef, useState } from 'react'
import './App.css'
import { AgentTraceTab } from './components/AgentTraceTab'
import { BatchResultsView } from './components/BatchResultsView'
import { CodeInputPanel } from './components/CodeInputPanel'
import { FindingsTab } from './components/FindingsTab'
import { Header } from './components/Header'
import { HistoryDrawer } from './components/HistoryDrawer'
import { HowItWorks } from './components/HowItWorks'
import { AVAILABLE_FIXTURES } from './fixtures'
import { useBackendStatus } from './hooks/useBackendStatus'
import { useBatchReview } from './hooks/useBatchReview'
import {
  MAX_SPLIT_PERCENT,
  MIN_SPLIT_PERCENT,
  useLayoutPreferences,
} from './hooks/useLayoutPreferences'
import { useLiveReview } from './hooks/useLiveReview'
import { useReplay } from './hooks/useReplay'
import { useReviewHistory } from './hooks/useReviewHistory'
import { useSamples } from './hooks/useSamples'
import { useTheme } from './hooks/useTheme'
import { formatElapsed } from './lib/reviewHelpers'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

function App() {
  const { theme, toggleTheme } = useTheme()
  const [helpOpen, setHelpOpen] = useState(false)
  const {
    splitPercent,
    traceCollapsed,
    setSplitPercent,
    toggleTraceCollapsed,
  } = useLayoutPreferences()

  const workspaceRef = useRef(null)
  const historyButtonRef = useRef(null)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [savedViewInfo, setSavedViewInfo] = useState(null)

  const {
    items: historyItems,
    total: historyTotal,
    loading: historyLoading,
    error: historyError,
    storeCode,
    settingsSaving,
    fetchReviews,
    fetchSettings,
    updateStoreCode,
    loadReviewDetail,
    deleteReview,
    deleteAllReviews,
  } = useReviewHistory(API_BASE_URL)

  const {
    backendStatus,
    llmMode,
    modelName,
    maxCodeChars,
    batchLimits,
    refreshBackendStatus,
  } = useBackendStatus(API_BASE_URL)
  const {
    samples,
    samplesLoading,
    samplesError,
    selectedSampleId,
    sampleContentLoading,
    selectSample,
    clearSelectedSample,
  } = useSamples({ apiBaseUrl: API_BASE_URL, backendStatus })

  const {
    reviewState,
    dispatch,
    elapsedMs,
    idleSeconds,
    runSeq,
    runError,
    canRetry,
    cooldownSeconds,
    startLiveReview,
    stopLiveReview,
    resetReview,
    clearRunError,
    beginActivityTracking,
    touchActivity,
  } = useLiveReview(API_BASE_URL, { onStreamSuccess: refreshBackendStatus })

  const {
    batchState,
    elapsedMs: batchElapsedMs,
    idleSeconds: batchIdleSeconds,
    runError: batchRunError,
    canRetry: batchCanRetry,
    cooldownSeconds: batchCooldownSeconds,
    startBatchReview,
    stopBatchReview,
    resetBatch,
    selectBatchFile,
  } = useBatchReview(API_BASE_URL, { onStreamSuccess: refreshBackendStatus })

  const [sourceMode, setSourceMode] = useState('single')
  const lastBatchPayloadRef = useRef(null)
  const [code, setCode] = useState('')
  const [filename, setFilename] = useState('snippet.py')
  const [language, setLanguage] = useState('python')
  const [mode, setMode] = useState('code')
  const [highlightedRange, setHighlightedRange] = useState(null)
  const [selectedFindingId, setSelectedFindingId] = useState(null)
  const [activeTab, setActiveTab] = useState('trace')

  const isRunning = reviewState.status === 'running'
  const isBatchRunning = batchState.status === 'running'
  const anyRunning = isRunning || isBatchRunning

  const handleBeforeReplayStart = useCallback(() => {
    setHighlightedRange(null)
    setSelectedFindingId(null)
    setActiveTab('trace')
    beginActivityTracking()
  }, [beginActivityTracking])

  const {
    selectedFixtureId,
    setSelectedFixtureId,
    replaySpeed,
    setReplaySpeed,
    startReplay,
    stopReplay,
  } = useReplay({
    dispatch,
    isRunning,
    onBeforeStart: handleBeforeReplayStart,
    onEventDispatched: touchActivity,
  })

  async function handleSelectSample(sampleId) {
    setHighlightedRange(null)
    setSelectedFindingId(null)
    clearRunError()
    const detail = await selectSample(sampleId)
    if (detail) {
      setCode(detail.content || '')
      setFilename(detail.filename || 'snippet.py')
      setLanguage(detail.language || 'python')
      setMode(detail.mode === 'diff' ? 'diff' : 'code')
    }
  }

  function handleClear() {
    if (isRunning) {
      return
    }
    stopReplay()
    clearSelectedSample()
    setCode('')
    setFilename('snippet.py')
    setLanguage('python')
    setMode('code')
    setHighlightedRange(null)
    setSelectedFindingId(null)
    resetReview()
  }

  function handleRunReview() {
    if (isRunning) {
      return
    }
    stopReplay()
    setSavedViewInfo(null)
    setHighlightedRange(null)
    setSelectedFindingId(null)
    setActiveTab('trace')
    startLiveReview({ code, filename, language, mode })
  }

  function handleOpenHistory() {
    setHistoryOpen(true)
    fetchReviews()
    fetchSettings()
  }

  async function handleOpenSavedReview(reviewId) {
    try {
      const detail = await loadReviewDetail(reviewId)
      stopReplay()
      setHighlightedRange(null)
      setSelectedFindingId(null)
      setFilename(detail.filename || 'snippet.py')
      setLanguage(detail.language || 'python')
      setMode(detail.mode === 'diff' ? 'diff' : 'code')
      setCode(detail.stored_code && detail.code ? detail.code : '')
      setSavedViewInfo({
        id: detail.id,
        createdAt: detail.created_at,
        storedCode: detail.stored_code,
      })
      dispatch({
        type: 'LOAD_SAVED',
        result: detail.result,
        trace: detail.trace || [],
        sourceLabel: 'Saved review',
      })
      setActiveTab('findings')
      setHistoryOpen(false)
    } catch {
      // Error surfaced by drawer/loadReviewDetail
    }
  }

  function handleExitSavedView() {
    setSavedViewInfo(null)
    resetReview()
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

  function handleSelectFindingFromEditor(finding) {
    if (!finding) {
      return
    }
    setSelectedFindingId(finding.id || null)
    if (finding.line_start) {
      setHighlightedRange({
        start: finding.line_start,
        end: finding.line_end || finding.line_start,
      })
    }
    setActiveTab('findings')
  }

  function handleResizerPointerDown(event) {
    if (!workspaceRef.current) {
      return
    }
    event.preventDefault()
    const rect = workspaceRef.current.getBoundingClientRect()
    if (!rect.width) {
      return
    }

    function onMove(moveEvent) {
      const pct = ((moveEvent.clientX - rect.left) / rect.width) * 100
      setSplitPercent(pct)
    }

    function onUp() {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }

    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
  }

  function handleResizerKeyDown(event) {
    if (event.key === 'ArrowLeft') {
      event.preventDefault()
      setSplitPercent((prev) => prev - 2)
    } else if (event.key === 'ArrowRight') {
      event.preventDefault()
      setSplitPercent((prev) => prev + 2)
    } else if (event.key === 'Home') {
      event.preventDefault()
      setSplitPercent(MIN_SPLIT_PERCENT)
    } else if (event.key === 'End') {
      event.preventDefault()
      setSplitPercent(MAX_SPLIT_PERCENT)
    }
  }

  function handleRunBatch(files) {
    if (anyRunning) {
      return
    }
    stopReplay()
    setSavedViewInfo(null)
    setHighlightedRange(null)
    setSelectedFindingId(null)
    lastBatchPayloadRef.current = files
    startBatchReview(files)
  }

  function handleRetryBatch() {
    if (!lastBatchPayloadRef.current || anyRunning) {
      return
    }
    handleRunBatch(lastBatchPayloadRef.current)
  }

  function handleSourceModeChange(nextMode) {
    if (anyRunning) {
      return
    }
    setSourceMode(nextMode)
    setHighlightedRange(null)
    setSelectedFindingId(null)
  }

  const activeFindings =
    reviewState.result?.findings || reviewState.liveFindings || []
  const findingsCount = activeFindings.length
  const totalDurationMs = reviewState.result?.duration_ms ?? elapsedMs

  const isBatchMode = sourceMode !== 'single'
  const batchReadOnly = isBatchMode && batchState.status !== 'idle'
  const selectedBatchFile =
    batchState.files.find((f) => f.index === batchState.selectedFileIndex) ||
    batchState.files[0] ||
    null
  const editorCode = batchReadOnly ? selectedBatchFile?.content || '' : code
  const editorFilename = batchReadOnly
    ? selectedBatchFile?.path || 'batch-file'
    : filename
  const editorLanguage = batchReadOnly
    ? selectedBatchFile?.language || 'auto'
    : language
  const editorMode = batchReadOnly
    ? selectedBatchFile?.mode || 'code'
    : mode
  const editorFindings = batchReadOnly
    ? selectedBatchFile?.result?.findings ||
      selectedBatchFile?.reviewState?.liveFindings ||
      []
    : activeFindings

  return (
    <div className="app-shell">
      <Header
        backendStatus={backendStatus}
        llmMode={llmMode}
        modelName={modelName}
        theme={theme}
        onToggleTheme={toggleTheme}
        helpOpen={helpOpen}
        onToggleHelp={() => setHelpOpen((prev) => !prev)}
        onOpenHistory={handleOpenHistory}
        historyButtonRef={historyButtonRef}
      />

      <HowItWorks
        open={helpOpen}
        onToggle={() => setHelpOpen((prev) => !prev)}
      />

      {savedViewInfo && (
        <div className="banner banner-neutral saved-view-banner" role="status">
          <div>
            <strong>
              Viewing saved review from{' '}
              {new Date(savedViewInfo.createdAt).toLocaleString()} (read-only)
            </strong>
            {!savedViewInfo.storedCode && (
              <span className="saved-no-code-note">
                {' '}
                — Source code was not stored for this review (privacy mode).
              </span>
            )}
          </div>
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={handleExitSavedView}
          >
            Back to live
          </button>
        </div>
      )}

      <main
        ref={workspaceRef}
        className="workspace-grid"
        style={{ '--split-left': `${splitPercent}%` }}
      >
        <CodeInputPanel
          sourceMode={sourceMode}
          onSourceModeChange={handleSourceModeChange}
          apiBaseUrl={API_BASE_URL}
          batchLimits={batchLimits}
          onRunBatch={handleRunBatch}
          onStopBatch={stopBatchReview}
          onClearBatch={() => {
            resetBatch()
            setHighlightedRange(null)
            setSelectedFindingId(null)
          }}
          onRetryBatch={handleRetryBatch}
          batchRunning={isBatchRunning}
          batchReadOnly={batchReadOnly}
          batchCooldownSeconds={batchCooldownSeconds}
          batchRunError={batchRunError}
          batchCanRetry={batchCanRetry}
          code={editorCode}
          onCodeChange={(next) => {
            setCode(next)
            setHighlightedRange(null)
            setSelectedFindingId(null)
            clearRunError()
          }}
          filename={editorFilename}
          onFilenameChange={setFilename}
          language={editorLanguage}
          onLanguageChange={setLanguage}
          detectedLanguage={reviewState.detectedLanguage}
          mode={editorMode}
          onModeChange={setMode}
          maxCodeChars={maxCodeChars}
          samples={samples}
          selectedSampleId={selectedSampleId}
          onSelectSample={handleSelectSample}
          samplesLoading={samplesLoading}
          samplesError={samplesError}
          sampleContentLoading={sampleContentLoading}
          highlightedRange={highlightedRange}
          findings={editorFindings}
          theme={theme}
          onSelectFinding={handleSelectFindingFromEditor}
          isRunning={anyRunning || Boolean(savedViewInfo)}
          cooldownSeconds={cooldownSeconds}
          runError={runError}
          canRetry={canRetry}
          onClear={handleClear}
          onRunReviewClick={handleRunReview}
          onStopClick={stopLiveReview}
          onRetryClick={handleRunReview}
        />

        <div
          className="split-resizer"
          role="separator"
          aria-label="Resize input and results panels"
          aria-orientation="vertical"
          aria-valuemin={MIN_SPLIT_PERCENT}
          aria-valuemax={MAX_SPLIT_PERCENT}
          aria-valuenow={splitPercent}
          tabIndex={0}
          onPointerDown={handleResizerPointerDown}
          onKeyDown={handleResizerKeyDown}
        />

        <section className="panel results-panel" aria-label="Review results">
          {isBatchMode && batchState.status !== 'idle' ? (
            <BatchResultsView
              batchState={batchState}
              apiBaseUrl={API_BASE_URL}
              maxLlmCallsPerBatch={batchLimits?.maxLlmCallsPerBatch ?? 40}
              elapsedMs={batchElapsedMs}
              idleSeconds={batchIdleSeconds}
              canRetry={batchCanRetry}
              onSelectFile={(index) => {
                selectBatchFile(index)
                setHighlightedRange(null)
                setSelectedFindingId(null)
              }}
              onStopBatch={stopBatchReview}
              onRetryBatch={handleRetryBatch}
              onJumpToLines={handleJumpToLines}
              highlightedRange={highlightedRange}
            />
          ) : (
            <>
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

            <div className="results-toolbar-right">
              {activeTab === 'trace' && (
                <button
                  type="button"
                  className="btn-secondary btn-compact"
                  aria-expanded={!traceCollapsed}
                  onClick={toggleTraceCollapsed}
                >
                  {traceCollapsed ? 'Show trace' : 'Hide trace'}
                </button>
              )}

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
                    onClick={startReplay}
                  >
                    Load demo result
                  </button>
                </div>
              )}
            </div>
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
                {traceCollapsed ? (
                  <div className="empty-state">
                    <p className="empty-title">Agent trace collapsed</p>
                    <p className="empty-subtitle">
                      Click <strong>Show trace</strong> above to view the live
                      agent timeline.
                    </p>
                  </div>
                ) : (
                  <AgentTraceTab
                    key={runSeq}
                    state={reviewState}
                    idleSeconds={idleSeconds}
                    canRetry={canRetry}
                    onStopClick={stopLiveReview}
                    onRetryClick={handleRunReview}
                  />
                )}
              </div>
            ) : (
              <div
                id="panel-findings"
                role="tabpanel"
                aria-labelledby="tab-findings"
              >
                <FindingsTab
                  state={reviewState}
                  code={code}
                  filename={filename}
                  isReadOnly={Boolean(savedViewInfo)}
                  highlightedRange={highlightedRange}
                  selectedFindingId={selectedFindingId}
                  onJumpToLines={handleJumpToLines}
                  onReplaceEditorCode={(nextCode) => {
                    setCode(nextCode)
                    setHighlightedRange(null)
                    setSelectedFindingId(null)
                  }}
                />
              </div>
            )}
          </div>
            </>
          )}
        </section>
      </main>

      <footer className="app-footer">
        Safety: Submitted code is analyzed statically as untrusted data and is
        never executed.
      </footer>

      <HistoryDrawer
        isOpen={historyOpen}
        onClose={() => setHistoryOpen(false)}
        returnFocusRef={historyButtonRef}
        items={historyItems}
        total={historyTotal}
        loading={historyLoading}
        error={historyError}
        storeCode={storeCode}
        settingsSaving={settingsSaving}
        onSearchChange={(filters) => fetchReviews({ ...filters, offset: 0 })}
        onLoadMore={(filters) => fetchReviews({ ...filters, append: true })}
        onOpenReview={handleOpenSavedReview}
        onDeleteReview={deleteReview}
        onDeleteAllReviews={deleteAllReviews}
        onToggleStoreCode={updateStoreCode}
        onLoadReviewDetail={loadReviewDetail}
      />
    </div>
  )
}

export default App
