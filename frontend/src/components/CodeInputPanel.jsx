import { useEffect, useMemo, useRef, useState } from 'react'
import { BatchSourcePanel } from './BatchSourcePanel'
import { CodeEditor } from './CodeEditor'
import './CodeInputPanel.css'

export function CodeInputPanel({
  sourceMode = 'single',
  onSourceModeChange,
  apiBaseUrl = '',
  batchLimits,
  onRunBatch,
  onStopBatch,
  onClearBatch,
  onRetryBatch,
  onEstimateChange,
  batchRunning = false,
  batchReadOnly = false,
  batchCooldownSeconds = 0,
  batchRunError = '',
  batchCanRetry = false,
  code,
  onCodeChange,
  filename,
  onFilenameChange,
  language,
  onLanguageChange,
  detectedLanguage,
  mode,
  onModeChange,
  maxCodeChars,
  samples,
  selectedSampleId,
  onSelectSample,
  samplesLoading,
  samplesError,
  sampleContentLoading,
  highlightedRange,
  findings,
  theme,
  onSelectFinding,
  isRunning,
  readOnly = false,
  cooldownSeconds,
  runError,
  canRetry,
  onClear,
  onRunReviewClick,
  onStopClick,
  onRetryClick,
}) {
  const [dropActive, setDropActive] = useState(false)
  const [wrapLines, setWrapLines] = useState(false)
  const [showWhitespace, setShowWhitespace] = useState(false)
  const [fontSize, setFontSize] = useState(13)
  const fileInputRef = useRef(null)
  const charCount = code.length
  const isEmpty = !code.trim()
  const isOverLimit = charCount > maxCodeChars
  const isReviewDisabled = isEmpty || isOverLimit || cooldownSeconds > 0

  useEffect(() => {
    function onShortcut(event) {
      if ((event.metaKey || event.ctrlKey) && event.key === 'Enter' && !isReviewDisabled && !isRunning && sourceMode === 'single') {
        event.preventDefault()
        onRunReviewClick?.()
      }
    }
    window.addEventListener('keydown', onShortcut)
    return () => window.removeEventListener('keydown', onShortcut)
  }, [isReviewDisabled, isRunning, sourceMode, onRunReviewClick])

  const selectedSample = useMemo(
    () => samples.find((s) => s.id === selectedSampleId) || null,
    [samples, selectedSampleId],
  )

  const editorLabel = mode === 'diff' ? 'Unified diff' : 'Source code'
  const editorPlaceholder =
    mode === 'diff'
      ? 'Paste a unified git diff here or choose a sample above...'
      : 'Paste code here or choose a demo sample above...'

  async function loadFile(file) {
    if (!file || typeof onCodeChange !== 'function') return
    const text = await file.text()
    onCodeChange(text)
    onFilenameChange?.(file.name)
    const extension = file.name.split('.').pop()?.toLowerCase()
    const detected = ({ py: 'python', js: 'javascript', jsx: 'javascript', ts: 'typescript', tsx: 'typescript' })[extension]
    if (detected) onLanguageChange?.(detected)
  }

  return (
    <section className={`panel input-panel ${dropActive ? 'file-drop-active' : ''}`} aria-label="Code input" onDragOver={(event) => { if (sourceMode === 'single' && !isRunning) { event.preventDefault(); setDropActive(true) } }} onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setDropActive(false) }} onDrop={(event) => { event.preventDefault(); setDropActive(false); if (sourceMode === 'single' && !isRunning) void loadFile(event.dataTransfer.files?.[0]) }}>
      {dropActive && <div className="file-drop-overlay" aria-live="polite">Drop a source file to load it</div>}
      <div className="panel-header">
        <h2 className="panel-title">Input</h2>
        {onSourceModeChange && (
          <div className="source-switch" role="group" aria-label="Input source">
            <button
              type="button"
              className={`mode-btn ${sourceMode === 'single' ? 'active' : ''}`}
              aria-pressed={sourceMode === 'single'}
              disabled={isRunning || batchRunning}
              onClick={() => onSourceModeChange('single')}
            >
              Single file
            </button>
            <button
              type="button"
              className={`mode-btn ${sourceMode === 'zip' ? 'active' : ''}`}
              aria-pressed={sourceMode === 'zip'}
              disabled={isRunning || batchRunning}
              onClick={() => onSourceModeChange('zip')}
            >
              Zip upload
            </button>
            <button
              type="button"
              className={`mode-btn ${sourceMode === 'github' ? 'active' : ''}`}
              aria-pressed={sourceMode === 'github'}
              disabled={isRunning || batchRunning}
              onClick={() => onSourceModeChange('github')}
            >
              GitHub URL
            </button>
          </div>
        )}
        {sourceMode === 'single' && (
          <div className="mode-toggle" role="group" aria-label="Review mode">
            <button
              type="button"
              className={`mode-btn ${mode === 'code' ? 'active' : ''}`}
              aria-pressed={mode === 'code'}
              disabled={isRunning}
              onClick={() => onModeChange('code')}
            >
              Code
            </button>
            <button
              type="button"
              className={`mode-btn ${mode === 'diff' ? 'active' : ''}`}
              aria-pressed={mode === 'diff'}
              disabled={isRunning}
              onClick={() => onModeChange('diff')}
            >
              Diff
            </button>
          </div>
        )}
        {sourceMode === 'single' && <><input ref={fileInputRef} type="file" hidden accept=".py,.js,.jsx,.ts,.tsx,.txt,.java,.go,.rs,.cpp,.c,.h,.cs,.rb,.php,.swift,.kt" aria-label="Choose a code file" onChange={(event) => { void loadFile(event.target.files?.[0]); event.target.value = '' }} /><button type="button" className="btn-secondary btn-compact" disabled={isRunning} onClick={() => fileInputRef.current?.click()}>Upload file</button></>}
      </div>

      {sourceMode !== 'single' ? (
        <>
          <BatchSourcePanel
            sourceMode={sourceMode}
            apiBaseUrl={apiBaseUrl}
            batchLimits={batchLimits}
            isRunning={batchRunning}
            cooldownSeconds={batchCooldownSeconds}
            runError={batchRunError}
            canRetry={batchCanRetry}
            onRunBatch={onRunBatch}
            onStopBatch={onStopBatch}
            onClearBatch={onClearBatch}
            onRetryBatch={onRetryBatch}
            onEstimateChange={onEstimateChange}
          />
          {batchReadOnly && (
            <div className="editor-section batch-readonly-preview">
              <div className="editor-top-bar">
                <label id="code-editor-label" className="field-label">
                  {filename || editorLabel} (read-only)
                </label>
              </div>
              <CodeEditor
                code={code}
                onChange={() => {}}
                language={language}
                detectedLanguage={detectedLanguage}
                filename={filename}
                mode={mode}
                theme={theme}
                disabled={true}
                ariaLabel={editorLabel}
                findings={findings}
                highlightedRange={highlightedRange}
                onSelectFinding={onSelectFinding}
              />
            </div>
          )}
        </>
      ) : (
        <>

      <div className="field-group">
        <label className="field-label" htmlFor="sample-picker">
          Demo sample
        </label>
        <div className="sample-select-row">
          <select
            id="sample-picker"
            className="select-input"
            value={selectedSampleId}
            disabled={isRunning || samplesLoading || sampleContentLoading}
            onChange={(e) => onSelectSample(e.target.value)}
          >
            <option value="">
              {samplesLoading ? 'Loading samples...' : 'Choose a demo sample...'}
            </option>
            {samples.map((sample) => (
              <option key={sample.id} value={sample.id}>
                {sample.display_name} ({sample.language} · {sample.mode})
              </option>
            ))}
          </select>
        </div>
        {samplesError && (
          <p className="inline-error" role="alert">
            {samplesError}
          </p>
        )}
        {selectedSample && (
          <p className="field-hint">{selectedSample.description}</p>
        )}
      </div>

      <div className="meta-row">
        <div className="field-group">
          <label className="field-label" htmlFor="filename-input">
            Filename
          </label>
          <input
            id="filename-input"
            type="text"
            className="text-input"
            value={filename}
            disabled={isRunning}
            placeholder="snippet.py"
            onChange={(e) => onFilenameChange(e.target.value)}
          />
        </div>
        <div className="field-group">
          <label className="field-label" htmlFor="language-select">
            Language
          </label>
          <select
            id="language-select"
            className="select-input"
            value={language}
            disabled={isRunning}
            onChange={(e) => onLanguageChange(e.target.value)}
          >
            <option value="python">Python</option>
            <option value="javascript">JavaScript</option>
            <option value="typescript">TypeScript</option>
            <option value="auto">Auto-detect</option>
            <option value="other">Other</option>
          </select>
        </div>
      </div>

      <div className="editor-section">
        <div className="editor-top-bar">
          <label id="code-editor-label" className="field-label">
            {editorLabel}
          </label>
          <div className="char-meter">
            <span className={`char-counter ${isOverLimit ? 'char-counter-over' : ''}`} aria-live="polite">
              {charCount.toLocaleString()} / {maxCodeChars.toLocaleString()} chars
            </span>
            <progress className={`char-progress ${isOverLimit ? 'char-progress-over' : ''}`} value={Math.min(charCount, maxCodeChars)} max={Math.max(1, maxCodeChars)} aria-label="Code character limit" />
          </div>
          <div className="editor-view-controls" role="group" aria-label="Editor display options">
            <label><input type="checkbox" aria-label="Wrap lines" checked={wrapLines} onChange={(event) => setWrapLines(event.target.checked)} />Wrap</label>
            <label><input type="checkbox" aria-label="Show whitespace" checked={showWhitespace} onChange={(event) => setShowWhitespace(event.target.checked)} />Whitespace</label>
            <div className="font-size-stepper" role="group" aria-label="Editor font size"><button type="button" aria-label="Decrease editor font size" disabled={fontSize <= 11} onClick={() => setFontSize((size) => Math.max(11, size - 1))}>−</button><span>{fontSize}px</span><button type="button" aria-label="Increase editor font size" disabled={fontSize >= 18} onClick={() => setFontSize((size) => Math.min(18, size + 1))}>+</button></div>
          </div>
        </div>

        <CodeEditor
          code={code}
          onChange={onCodeChange}
          language={language}
          detectedLanguage={detectedLanguage}
          filename={filename}
          mode={mode}
          theme={theme}
          disabled={isRunning || readOnly}
          placeholder={editorPlaceholder}
          ariaLabel={editorLabel}
          findings={findings}
          highlightedRange={highlightedRange}
          onSelectFinding={onSelectFinding}
          wrapLines={wrapLines}
          showWhitespace={showWhitespace}
          fontSize={fontSize}
        />

        {isEmpty && (
          <p className="field-hint">
            Enter code or pick a demo sample to enable review.
          </p>
        )}
        {isOverLimit && (
          <p className="inline-error" role="alert">
            Code exceeds the {maxCodeChars.toLocaleString()} character limit. Shorten
            the input before running a review.
          </p>
        )}
      </div>

      <div className="panel-actions compose-actions">
        {isRunning ? (
          <button type="button" className="btn-danger" onClick={onStopClick}>Stop</button>
        ) : (
          <button type="button" className="btn-primary" disabled={isReviewDisabled} title={isReviewDisabled ? isOverLimit ? `Code exceeds ${maxCodeChars.toLocaleString()} characters` : cooldownSeconds > 0 ? `Wait ${cooldownSeconds}s before running another review` : 'Enter code or pick a sample' : 'Run review (⌘/Ctrl+Enter)'} onClick={onRunReviewClick}>
            {cooldownSeconds > 0 ? `Wait (${cooldownSeconds}s)` : 'Run review'}
          </button>
        )}
        <button type="button" className="btn-secondary" disabled={isRunning} onClick={onClear}>Clear</button>
        {canRetry && !isRunning && <button type="button" className="btn-secondary" onClick={onRetryClick}>Retry</button>}
      </div>

      {runError && (
        <p className="inline-error run-feedback" role="alert">
          {runError}
        </p>
      )}
        </>
      )}
    </section>
  )
}
