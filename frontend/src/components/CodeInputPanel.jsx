import { useEffect, useMemo, useRef } from 'react'

const LINE_HEIGHT_PX = 21

export function CodeInputPanel({
  code,
  onCodeChange,
  filename,
  onFilenameChange,
  language,
  onLanguageChange,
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
  isRunning,
  cooldownSeconds,
  runError,
  canRetry,
  onClear,
  onRunReviewClick,
  onStopClick,
  onRetryClick,
}) {
  const textareaRef = useRef(null)
  const gutterRef = useRef(null)
  const highlightLayerRef = useRef(null)

  const lines = useMemo(() => {
    const split = code ? code.split('\n') : ['']
    return split.length > 0 ? split : ['']
  }, [code])

  const charCount = code.length
  const isEmpty = !code.trim()
  const isOverLimit = charCount > maxCodeChars
  const isReviewDisabled = isEmpty || isOverLimit || cooldownSeconds > 0

  const selectedSample = useMemo(
    () => samples.find((s) => s.id === selectedSampleId) || null,
    [samples, selectedSampleId],
  )

  useEffect(() => {
    if (!highlightedRange || !textareaRef.current) {
      return
    }
    const targetLine = Math.max(1, highlightedRange.start || 1)
    const nextScrollTop = Math.max(0, (targetLine - 3) * LINE_HEIGHT_PX)
    textareaRef.current.scrollTop = nextScrollTop
    if (gutterRef.current) {
      gutterRef.current.scrollTop = nextScrollTop
    }
    if (highlightLayerRef.current) {
      highlightLayerRef.current.scrollTop = nextScrollTop
    }
  }, [highlightedRange])

  function handleEditorScroll(event) {
    const top = event.target.scrollTop
    if (gutterRef.current) {
      gutterRef.current.scrollTop = top
    }
    if (highlightLayerRef.current) {
      highlightLayerRef.current.scrollTop = top
    }
  }

  function isLineHighlighted(lineNum) {
    if (!highlightedRange || !highlightedRange.start) {
      return false
    }
    const end = highlightedRange.end || highlightedRange.start
    return lineNum >= highlightedRange.start && lineNum <= end
  }

  return (
    <section className="panel input-panel" aria-label="Code input">
      <div className="panel-header">
        <h2 className="panel-title">Input</h2>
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
      </div>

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
            <option value="other">Other</option>
          </select>
        </div>
      </div>

      <div className="editor-section">
        <div className="editor-top-bar">
          <label className="field-label" htmlFor="code-editor">
            {mode === 'diff' ? 'Unified diff' : 'Source code'}
          </label>
          <span
            className={`char-counter ${isOverLimit ? 'char-counter-over' : ''}`}
            aria-live="polite"
          >
            {charCount.toLocaleString()} / {maxCodeChars.toLocaleString()} chars
          </span>
        </div>

        <div className="editor-frame">
          <div ref={gutterRef} className="editor-gutter" aria-hidden="true">
            {lines.map((_, idx) => {
              const lineNum = idx + 1
              const active = isLineHighlighted(lineNum)
              return (
                <div
                  key={lineNum}
                  className={`gutter-line ${active ? 'gutter-line-active' : ''}`}
                >
                  {lineNum}
                </div>
              )
            })}
          </div>

          <div className="editor-body">
            <div
              ref={highlightLayerRef}
              className="editor-highlight-layer"
              aria-hidden="true"
            >
              {lines.map((_, idx) => {
                const lineNum = idx + 1
                const active = isLineHighlighted(lineNum)
                return (
                  <div
                    key={lineNum}
                    className={`highlight-line ${active ? 'highlight-line-active' : ''}`}
                  />
                )
              })}
            </div>
            <textarea
              ref={textareaRef}
              id="code-editor"
              className="code-textarea"
              value={code}
              disabled={isRunning}
              onChange={(e) => onCodeChange(e.target.value)}
              onScroll={handleEditorScroll}
              spellCheck={false}
              placeholder={
                mode === 'diff'
                  ? 'Paste a unified git diff here or choose a sample above...'
                  : 'Paste code here or choose a demo sample above...'
              }
            />
          </div>
        </div>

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

      <div className="panel-actions">
        {isRunning ? (
          <button
            type="button"
            className="btn-danger"
            onClick={onStopClick}
          >
            Stop
          </button>
        ) : (
          <button
            type="button"
            className="btn-primary"
            disabled={isReviewDisabled}
            onClick={onRunReviewClick}
          >
            {cooldownSeconds > 0
              ? `Wait (${cooldownSeconds}s)`
              : 'Run review'}
          </button>
        )}

        <button
          type="button"
          className="btn-secondary"
          disabled={isRunning}
          onClick={onClear}
        >
          Clear
        </button>

        {canRetry && !isRunning && (
          <button
            type="button"
            className="btn-secondary"
            onClick={onRetryClick}
          >
            Retry
          </button>
        )}
      </div>

      {runError && (
        <p className="inline-error run-feedback" role="alert">
          {runError}
        </p>
      )}
    </section>
  )
}
