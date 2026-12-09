import { useState } from 'react'
import { AgentTraceTab } from './AgentTraceTab'
import { BatchResultsView } from './BatchResultsView'
import { CodeInputPanel } from './CodeInputPanel'
import { FindingsTab } from './FindingsTab'
import { CodeEditor } from './CodeEditor'
import { useReviewContext } from '../context/useReviewContext'
import { formatElapsed } from '../lib/reviewHelpers'

function AnalysisStage({ state, elapsedMs, idleSeconds, onStop, onRetry, canRetry, findings, sourceCode, sourceFilename, sourceLanguage, theme, filename, selectedFindingId, onJumpToLines, onReplaceEditorCode, onClearSelectedFinding, samples, selectedSampleId }) {
  const [traceOpen, setTraceOpen] = useState(false)
  const [view, setView] = useState('progress')
  const done = state.status === 'done'
  const events = state.events || []
  const hasPlan = Boolean(state.plan) || events.some((event) => event.type === 'plan')
  const hasTools = events.some((event) => event.type === 'tool_call' || event.type === 'tool_result')
  const specialistNames = ['bug_specialist', 'security_specialist', 'performance_specialist', 'style_specialist']
  const specialists = specialistNames.map((name) => [name, state.agents?.[name]]).filter(([, agent]) => agent)
  const specialistsComplete = specialists.length > 0 && specialists.every(([, agent]) => ['done', 'failed', 'skipped'].includes(agent.status))
  const verifierDone = state.agents?.verifier?.status === 'done' || Boolean(state.verifyMeta)
  const steps = [
    { title: 'Prepare review', detail: 'Loading source and review context', complete: events.some((event) => event.type === 'started') },
    { title: 'Static analysis', detail: 'Running language and security checks', complete: hasTools },
    { title: 'Planning', detail: state.plan?.reasoning || 'Selecting focused specialist checks', complete: hasPlan },
    { title: 'Specialists', detail: specialists.length ? specialists.map(([name, agent]) => `${name.replace('_specialist', '')}: ${agent.status}`).join(' · ') : 'Bug, security, performance, and style agents', complete: specialistsComplete },
    { title: 'Verification', detail: 'Checking and deduplicating findings', complete: verifierDone },
    { title: 'Complete', detail: done ? 'Review results are ready' : 'Waiting for analysis to finish', complete: done },
  ]
  const currentIndex = steps.findIndex((step) => !step.complete)
  const currentEvents = events.slice(-4).reverse()
  const llmCalls = state.result?.llm_calls_used ?? events.filter((event) => event.type === 'thinking' || event.type === 'agent_start').length
  const counts = findings.reduce((acc, finding) => { acc[finding.severity || 'info'] = (acc[finding.severity || 'info'] || 0) + 1; return acc }, {})

  return (
    <section className="analysis-stage" aria-label="Review analysis">
      <div className="analysis-heading">
        <span className={`analysis-orb ${done ? 'complete' : ''}`} aria-hidden="true">{done ? '✓' : '✦'}</span>
        {state.sourceLabel && <span className={`tag ${state.sourceLabel === 'Live stream' ? 'tag-live' : 'tag-demo'}`}>{state.sourceLabel}</span>}
        <p className="eyebrow">{done ? 'Analysis complete' : state.status === 'error' ? 'Analysis stopped' : state.status === 'cancelled' ? 'Analysis cancelled' : 'Live analysis'}</p>
        <h1>{done ? 'Your review is ready' : state.status === 'error' ? 'The review could not finish' : state.status === 'cancelled' ? 'The review was stopped' : 'Your code is being reviewed'}</h1>
        <p className="analysis-subtitle">{done ? `${findings.length} finding${findings.length === 1 ? '' : 's'} identified` : 'Specialists are checking your code for correctness, security, performance, and maintainability.'}</p>
      </div>

      <div className="analysis-metrics" aria-label="Live review metrics">
        <div><span>Elapsed</span><strong>{formatElapsed(elapsedMs)}</strong></div>
        <div><span>Findings</span><strong>{findings.length}</strong></div>
        <div><span>Model calls</span><strong>{llmCalls}</strong></div>
        {state.status === 'running' && <div><span>Last activity</span><strong>{idleSeconds}s ago</strong></div>}
      </div>

      <div className="analysis-view-tabs" role="tablist" aria-label="Analysis views"><button role="tab" type="button" aria-selected={view === 'progress'} onClick={() => setView('progress')}>Progress</button><button role="tab" type="button" aria-selected={view === 'findings'} onClick={() => setView('findings')}>Findings <span>{findings.length}</span></button></div>
      {view === 'progress' && <div className="analysis-content">
        <ol className="analysis-stepper" aria-label="Review pipeline progress">
          {steps.map((step, index) => {
            const status = step.complete ? 'done' : index === currentIndex && state.status === 'running' ? 'active' : 'pending'
            return <li key={step.title} className={`analysis-step analysis-step-${status}`}><span className="analysis-step-icon" aria-hidden="true">{status === 'done' ? '✓' : status === 'active' ? <span className="analysis-spinner" /> : index + 1}</span><div><strong>{step.title}</strong><p>{step.detail}</p></div></li>
          })}
        </ol>
        <div className="analysis-activity">
          <div className="analysis-activity-head"><h2>Live activity</h2><span className="activity-pulse" aria-hidden="true" />{state.status === 'running' ? 'Streaming' : state.status}</div>
          {state.errorMessage && <div className="banner banner-error" role="alert">{state.errorMessage}</div>}
          {state.warnings?.length > 0 && <div className="banner banner-warning" role="status">{state.warnings.length} review warning{state.warnings.length === 1 ? '' : 's'} · check the agent trace for details</div>}
          <ul className="activity-list">{currentEvents.map((event, index) => <li key={`${event.id || event.timestamp || event.type}-${index}`}><span className="activity-dot" /><div><strong>{event.agent || event.type?.replaceAll('_', ' ') || 'Agent update'}</strong><p>{event.message || event.content || event.tool || 'Review activity received'}</p></div></li>)}</ul>
          {findings.length > 0 && <div className="found-strip"><strong>{findings.length} finding{findings.length === 1 ? '' : 's'} so far</strong><div className="analysis-severity-summary"><span className="analysis-severity-bar" aria-label="Live severity distribution">{Object.entries(counts).map(([severity, count]) => <i key={severity} className={`sev-bar-${severity}`} style={{ flexGrow: count }} />)}</span>{Object.entries(counts).map(([severity, count]) => <span key={severity} className={`severity-pill sev-${severity}`}>{severity}: {count}</span>)}</div></div>}
        </div>
      </div>
      }
      {view === 'findings' && <div className="analysis-inspect-view"><FindingsTab state={state} code={sourceCode} filename={sourceFilename || filename} theme={theme} highlightedRange={null} selectedFindingId={selectedFindingId} onClearSelectedFinding={onClearSelectedFinding} onJumpToLines={onJumpToLines} onReplaceEditorCode={onReplaceEditorCode} isReadOnly /></div>}

      <div className="analysis-actions">
        <button type="button" className="btn-secondary" onClick={() => setTraceOpen(true)}>View agent trace</button>
        {state.status === 'running' && <button type="button" className="btn-danger" onClick={onStop}>Stop</button>}
        {canRetry && state.status !== 'running' && <button type="button" className="btn-primary" onClick={onRetry}>Retry review</button>}
        {done && <span className="analysis-complete-note">Results are ready below ↓</span>}
      </div>

      <details className="analysis-source">
        <summary>Source under review <span>{sourceFilename}</span></summary>
        <div className="analysis-source-picker"><label htmlFor="analysis-sample-picker">Demo sample</label><select id="analysis-sample-picker" className="select-input" value={selectedSampleId} disabled><option value="">No sample selected</option>{samples.map((sample) => <option key={sample.id} value={sample.id}>{sample.display_name}</option>)}</select></div>
        <div className="analysis-source-editor"><CodeEditor code={sourceCode} onChange={() => {}} language={sourceLanguage} filename={sourceFilename} mode="code" theme={theme} disabled ariaLabel="Source code" findings={findings} /></div>
      </details>

      {traceOpen && <div className="trace-drawer-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setTraceOpen(false) }}><aside className="trace-drawer" role="dialog" aria-modal="true" aria-label="Full agent trace"><header><div><p className="eyebrow">Review diagnostics</p><h2>Agent trace</h2></div><button type="button" className="icon-btn" aria-label="Close agent trace" onClick={() => setTraceOpen(false)}>×</button></header><AgentTraceTab state={state} idleSeconds={idleSeconds} canRetry={canRetry} onStopClick={onStop} onRetryClick={onRetry} /></aside></div>}
    </section>
  )
}

export function ReviewWorkspace({ readOnly = false }) {
  const {
    apiBaseUrl, theme, savedViewInfo, maxCodeChars, batchLimits, samples, samplesLoading, samplesError,
    selectedSampleId, sampleContentLoading, reviewState, elapsedMs, idleSeconds, runError, canRetry,
    cooldownSeconds, stopLiveReview, clearRunError, batchState, batchElapsedMs, batchIdleSeconds, batchRunError,
    batchCanRetry, batchCooldownSeconds, stopBatchReview, resetBatch, selectBatchFile, setBatchEstimate,
    sourceMode, code, setCode, filename, setFilename, language, setLanguage, mode, setMode, highlightedRange,
    setHighlightedRange, selectedFindingId, setSelectedFindingId, isBatchRunning, anyRunning,
    handleSelectSample, handleClear, handleRunReview, handleJumpToLines, handleSelectFindingFromEditor,
    handleRunBatch, handleRetryBatch, handleSourceModeChange, handleStartNewReview,
  } = useReviewContext()

  const findings = reviewState.result?.findings || reviewState.liveFindings || []
  const isBatchMode = sourceMode !== 'single'
  const batchReadOnly = isBatchMode && batchState.status !== 'idle'
  const selectedBatchFile = batchState.files.find((file) => file.index === batchState.selectedFileIndex) || batchState.files[0] || null
  const editorCode = batchReadOnly ? selectedBatchFile?.content || '' : code
  const editorFilename = batchReadOnly ? selectedBatchFile?.path || 'batch-file' : filename
  const editorLanguage = batchReadOnly ? selectedBatchFile?.language || 'auto' : language
  const editorMode = batchReadOnly ? selectedBatchFile?.mode || 'code' : mode
  const editorFindings = batchReadOnly ? selectedBatchFile?.result?.findings || selectedBatchFile?.reviewState?.liveFindings || [] : findings
  const isSavedReadOnly = readOnly || Boolean(savedViewInfo)
  const [editingResults, setEditingResults] = useState(false)
  const [editingResult, setEditingResult] = useState(null)
  const isEditingCurrentResult = editingResults && reviewState.result === editingResult
  const stage = anyRunning ? 'running' : isEditingCurrentResult || (reviewState.status === 'idle' && batchState.status === 'idle' && !isSavedReadOnly) ? 'compose' : 'results'
  const elapsed = isBatchMode ? batchElapsedMs : elapsedMs
  const currentReviewState = isBatchMode && batchReadOnly ? selectedBatchFile?.reviewState || reviewState : reviewState
  const currentFindings = isBatchMode && batchReadOnly ? selectedBatchFile?.result?.findings || selectedBatchFile?.reviewState?.liveFindings || [] : findings

  const editorProps = {
    sourceMode, onSourceModeChange: handleSourceModeChange, apiBaseUrl, batchLimits, onRunBatch: handleRunBatch,
    onStopBatch: stopBatchReview, onClearBatch: () => { resetBatch(); setBatchEstimate(null); setHighlightedRange(null); setSelectedFindingId(null) },
    onRetryBatch: handleRetryBatch, onEstimateChange: setBatchEstimate, batchRunning: isBatchRunning, batchReadOnly,
    batchCooldownSeconds, batchRunError, batchCanRetry, code: editorCode,
    onCodeChange: (next) => { setCode(next); setHighlightedRange(null); setSelectedFindingId(null); clearRunError() },
    filename: editorFilename, onFilenameChange: setFilename, language: editorLanguage, onLanguageChange: setLanguage,
    detectedLanguage: reviewState.detectedLanguage, mode: editorMode, onModeChange: setMode, maxCodeChars, samples,
    selectedSampleId, onSelectSample: handleSelectSample, samplesLoading, samplesError, sampleContentLoading,
    highlightedRange, findings: editorFindings, theme, onSelectFinding: handleSelectFindingFromEditor,
    isRunning: anyRunning || isSavedReadOnly, readOnly: stage === 'results' || isSavedReadOnly, cooldownSeconds,
    runError, canRetry, onClear: handleClear,
    onRunReviewClick: () => { setEditingResults(false); handleRunReview() }, onStopClick: stopLiveReview,
    onRetryClick: handleRunReview,
  }

  return <main className={`review-workspace review-stage-${stage}`}>
    {stage === 'compose' && <div className="compose-stage"><CodeInputPanel {...editorProps} /></div>}
    {stage === 'running' && <AnalysisStage state={currentReviewState} elapsedMs={elapsed} idleSeconds={isBatchMode ? batchIdleSeconds : idleSeconds} onStop={isBatchMode ? stopBatchReview : stopLiveReview} onRetry={isBatchMode ? handleRetryBatch : handleRunReview} canRetry={isBatchMode ? batchCanRetry : canRetry} findings={currentFindings} sourceCode={editorCode} sourceFilename={editorFilename} sourceLanguage={editorLanguage} theme={theme} filename={filename} selectedFindingId={selectedFindingId} onClearSelectedFinding={() => setSelectedFindingId(null)} onJumpToLines={handleJumpToLines} onReplaceEditorCode={(nextCode) => { setCode(nextCode); setHighlightedRange(null); setSelectedFindingId(null) }} samples={samples} selectedSampleId={selectedSampleId} />}
    {stage === 'results' && <section className="findings-stage" aria-label="Review findings">
      {isBatchMode && batchState.status !== 'idle' ? <BatchResultsView batchState={batchState} apiBaseUrl={apiBaseUrl} maxLlmCallsPerBatch={batchLimits?.maxLlmCallsPerBatch ?? 40} elapsedMs={batchElapsedMs} idleSeconds={batchIdleSeconds} canRetry={batchCanRetry} onSelectFile={(index) => { selectBatchFile(index); setHighlightedRange(null); setSelectedFindingId(null) }} onStopBatch={stopBatchReview} onRetryBatch={handleRetryBatch} onJumpToLines={handleJumpToLines} highlightedRange={highlightedRange} /> : <>
        <FindingsTab state={reviewState} code={code} filename={filename} theme={theme} isReadOnly={isSavedReadOnly} maxCodeChars={maxCodeChars} runError={runError} cooldownSeconds={cooldownSeconds} onRunReview={handleRunReview} onEditCode={() => { setEditingResult(reviewState.result); setEditingResults(true) }} highlightedRange={highlightedRange} selectedFindingId={selectedFindingId} onClearSelectedFinding={() => setSelectedFindingId(null)} onJumpToLines={handleJumpToLines} onReplaceEditorCode={(nextCode) => { setCode(nextCode); setHighlightedRange(null); setSelectedFindingId(null) }} idleSeconds={idleSeconds} canRetry={canRetry} onStopReview={stopLiveReview} onRetryReview={handleRunReview} onNewReview={handleStartNewReview} />
      </>}
    </section>}
  </main>
}
