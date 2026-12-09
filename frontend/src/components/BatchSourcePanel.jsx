import { useRef, useState } from 'react'
import './BatchSourcePanel.css'

export function BatchSourcePanel({
  sourceMode, // 'zip' | 'github'
  apiBaseUrl = '',
  batchLimits,
  isRunning,
  cooldownSeconds,
  runError,
  canRetry,
  onRunBatch,
  onStopBatch,
  onClearBatch,
  onRetryBatch,
  onEstimateChange,
}) {
  const fileInputRef = useRef(null)
  const [dragOver, setDragOver] = useState(false)
  const [extracting, setExtracting] = useState(false)
  const [sourceError, setSourceError] = useState('')
  const [githubUrl, setGithubUrl] = useState('')
  const [fetchingGithub, setFetchingGithub] = useState(false)

  const [extractedFiles, setExtractedFiles] = useState([])
  const [skippedFiles, setSkippedFiles] = useState([])
  const [selectedPaths, setSelectedPaths] = useState([])
  const [estimate, setEstimate] = useState(null)
  const [estimating, setEstimating] = useState(false)
  const [quotaConfirmed, setQuotaConfirmed] = useState(false)

  const maxFiles = batchLimits?.maxFilesPerBatch ?? 10
  const maxZipBytes = batchLimits?.maxZipBytes ?? 2_000_000
  const githubEnabled = batchLimits?.githubFetchEnabled !== false

  function updateEstimate(next) {
    setEstimate(next)
    onEstimateChange?.(next)
  }

  async function requestEstimate(filesList, chosenPaths) {
    const chosen = filesList.filter((f) => chosenPaths.includes(f.path))
    if (chosen.length === 0) {
      updateEstimate(null)
      return
    }
    setEstimating(true)
    try {
      const res = await fetch(`${apiBaseUrl}/review/batch/estimate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          files: chosen.map((f) => ({
            path: f.path,
            content: f.content,
            language: f.language,
            mode: f.mode,
          })),
        }),
      })
      if (res.ok) {
        const data = await res.json()
        updateEstimate(data)
      } else {
        updateEstimate(null)
      }
    } catch {
      updateEstimate(null)
    } finally {
      setEstimating(false)
    }
  }

  async function handleZipFile(file) {
    if (!file) {
      return
    }
    setSourceError('')
    setQuotaConfirmed(false)

    if (!file.name.toLowerCase().endsWith('.zip')) {
      setSourceError('Please select a .zip archive file.')
      return
    }
    if (file.size > maxZipBytes) {
      setSourceError(
        `Zip file exceeds the ${maxZipBytes.toLocaleString()} byte limit.`,
      )
      return
    }

    setExtracting(true)
    try {
      const res = await fetch(`${apiBaseUrl}/files/extract-zip`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/zip' },
        body: file,
      })
      if (!res.ok) {
        let detail = `Failed to extract Zip (HTTP ${res.status}).`
        try {
          const body = await res.json()
          if (body?.detail) {
            detail = body.detail
          }
        } catch {
          // ignore
        }
        setSourceError(detail)
        return
      }
      const data = await res.json()
      const files = Array.isArray(data.files) ? data.files : []
      const skipped = Array.isArray(data.skipped) ? data.skipped : []
      const initialSelected = files.slice(0, maxFiles).map((f) => f.path)
      setExtractedFiles(files)
      setSkippedFiles(skipped)
      setSelectedPaths(initialSelected)
      await requestEstimate(files, initialSelected)
    } catch {
      setSourceError('Network error while uploading Zip archive.')
    } finally {
      setExtracting(false)
    }
  }

  async function handleFetchGithub(event) {
    event.preventDefault()
    if (!githubUrl.trim()) {
      setSourceError('Enter a public GitHub PR or file URL.')
      return
    }
    setSourceError('')
    setQuotaConfirmed(false)
    setFetchingGithub(true)
    try {
      const res = await fetch(`${apiBaseUrl}/files/fetch-github`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: githubUrl.trim() }),
      })
      if (!res.ok) {
        let detail = `GitHub fetch failed (HTTP ${res.status}).`
        try {
          const body = await res.json()
          if (body?.detail) {
            detail = body.detail
          }
        } catch {
          // ignore
        }
        setSourceError(detail)
        return
      }
      const data = await res.json()
      const files = Array.isArray(data.files) ? data.files : []
      const skipped = Array.isArray(data.skipped) ? data.skipped : []
      const initialSelected = files.slice(0, maxFiles).map((f) => f.path)
      setExtractedFiles(files)
      setSkippedFiles(skipped)
      setSelectedPaths(initialSelected)
      await requestEstimate(files, initialSelected)
    } catch {
      setSourceError('Network error while fetching from GitHub.')
    } finally {
      setFetchingGithub(false)
    }
  }

  function handleToggleFile(path) {
    setQuotaConfirmed(false)
    const exists = selectedPaths.includes(path)
    let next
    if (exists) {
      next = selectedPaths.filter((p) => p !== path)
    } else {
      if (selectedPaths.length >= maxFiles) {
        return
      }
      next = [...selectedPaths, path]
    }
    setSelectedPaths(next)
    void requestEstimate(extractedFiles, next)
  }

  const needsQuotaConfirm =
    (estimate?.total_estimated_llm_calls ?? 0) > 20
  const selectedFiles = extractedFiles.filter((f) =>
    selectedPaths.includes(f.path),
  )
  const canRun =
    !isRunning &&
    cooldownSeconds <= 0 &&
    selectedFiles.length > 0 &&
    Boolean(estimate?.valid) &&
    (!needsQuotaConfirm || quotaConfirmed)

  return (
    <div className="batch-source-panel">
      {sourceMode === 'zip' ? (
        <div
          className={`zip-dropzone ${dragOver ? 'zip-dropzone-active' : ''}`}
          onDragOver={(e) => {
            e.preventDefault()
            setDragOver(true)
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragOver(false)
            const dropped = e.dataTransfer?.files?.[0]
            void handleZipFile(dropped)
          }}
        >
          <label className="field-label" htmlFor="zip-file-input">
            Upload .zip archive (max {Math.round(maxZipBytes / 1000)} KB)
          </label>
          <input
            ref={fileInputRef}
            id="zip-file-input"
            type="file"
            accept=".zip,application/zip"
            disabled={isRunning || extracting}
            onChange={(e) => void handleZipFile(e.target.files?.[0])}
          />
          <p className="field-hint">
            Drag and drop a .zip file here or browse. Extracted strictly in
            memory.
          </p>
        </div>
      ) : (
        <form className="github-fetch-form" onSubmit={handleFetchGithub}>
          <label className="field-label" htmlFor="github-url-input">
            Public GitHub PR or file URL
          </label>
          <div className="github-fetch-row">
            <input
              id="github-url-input"
              type="url"
              className="text-input"
              placeholder="https://github.com/owner/repo/pull/123"
              value={githubUrl}
              disabled={isRunning || fetchingGithub || !githubEnabled}
              onChange={(e) => setGithubUrl(e.target.value)}
            />
            <button
              type="submit"
              className="btn-secondary btn-compact"
              disabled={isRunning || fetchingGithub || !githubEnabled}
            >
              {fetchingGithub ? 'Fetching...' : 'Fetch'}
            </button>
          </div>
          {!githubEnabled && (
            <p className="inline-error" role="alert">
              GitHub fetch is disabled by server configuration.
            </p>
          )}
        </form>
      )}

      {sourceError && (
        <p className="inline-error" role="alert">
          {sourceError}
        </p>
      )}

      {extractedFiles.length > 0 && (
        <div className="batch-file-picker">
          <div className="batch-file-picker-header">
            <span>
              Selected {selectedPaths.length} of {extractedFiles.length} files
              (max {maxFiles})
            </span>
          </div>
          <ul className="batch-file-checkboxes">
            {extractedFiles.map((f) => {
              const checked = selectedPaths.includes(f.path)
              return (
                <li key={f.path} className="batch-file-row">
                  <label className="batch-file-label">
                    <input
                      type="checkbox"
                      checked={checked}
                      disabled={
                        isRunning || (!checked && selectedPaths.length >= maxFiles)
                      }
                      onChange={() => handleToggleFile(f.path)}
                    />
                    <span className="batch-file-path">{f.path}</span>
                    <span className="tag">{f.language}</span>
                    <span className="tag">{f.mode}</span>
                  </label>
                </li>
              )
            })}
          </ul>
        </div>
      )}

      {skippedFiles.length > 0 && (
        <details className="batch-skipped-box">
          <summary>
            Skipped {skippedFiles.length} file
            {skippedFiles.length === 1 ? '' : 's'}
          </summary>
          <ul className="batch-skipped-list">
            {skippedFiles.map((s, idx) => (
              <li key={`${s.path}-${idx}`}>
                <code>{s.path}</code>: {s.reason}
              </li>
            ))}
          </ul>
        </details>
      )}

      {estimate && (
        <div className="batch-estimate-panel" aria-label="Batch review estimate">
          <div>
            <strong>Estimate:</strong> {estimate.file_count} file
            {estimate.file_count === 1 ? '' : 's'} ·{' '}
            {estimate.total_chars.toLocaleString()} chars · ~
            {estimate.total_estimated_llm_calls} LLM calls · ~
            {estimate.estimated_seconds}s
          </div>
          {estimating && <span className="field-hint">Updating estimate...</span>}
          {needsQuotaConfirm && (
            <label className="batch-quota-confirm">
              <input
                type="checkbox"
                checked={quotaConfirmed}
                disabled={isRunning}
                onChange={(e) => setQuotaConfirmed(e.target.checked)}
              />
              <span>
                This will use about {estimate.total_estimated_llm_calls} LLM
                calls of your quota
              </span>
            </label>
          )}
        </div>
      )}

      <div className="panel-actions">
        {isRunning ? (
          <button
            type="button"
            className="btn-danger"
            onClick={onStopBatch}
          >
            Stop
          </button>
        ) : (
          <button
            type="button"
            className="btn-primary"
            disabled={!canRun}
            onClick={() => onRunBatch(selectedFiles)}
          >
            {cooldownSeconds > 0
              ? `Wait (${cooldownSeconds}s)`
              : 'Run batch review'}
          </button>
        )}

        <button
          type="button"
          className="btn-secondary"
          disabled={isRunning}
          onClick={() => {
            setExtractedFiles([])
            setSkippedFiles([])
            setSelectedPaths([])
            updateEstimate(null)
            setSourceError('')
            setQuotaConfirmed(false)
            onClearBatch()
          }}
        >
          Clear
        </button>

        {canRetry && !isRunning && selectedFiles.length > 0 && (
          <button
            type="button"
            className="btn-secondary"
            onClick={() => onRetryBatch(selectedFiles)}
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
    </div>
  )
}
