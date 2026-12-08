import { useMemo, useState } from 'react'
import { formatElapsed } from '../lib/reviewHelpers'
import { computeRiskScore, SEVERITY_ORDER } from '../lib/riskScore'
import { AgentTraceTab } from './AgentTraceTab'
import { FindingsTab } from './FindingsTab'
import './BatchResultsView.css'

const SEVERITY_COLORS = {
  critical: 'var(--sev-critical-bg)',
  high: 'var(--status-danger-solid)',
  medium: 'var(--status-warning-dot)',
  low: 'var(--border-strong)',
  info: 'var(--brand-primary)',
}

function BatchSummaryDonut({ counts, total, score, level }) {
  const radius = 42
  const circumference = 2 * Math.PI * radius
  const segments = useMemo(() => {
    if (!total) {
      return []
    }
    let offset = 0
    const list = []
    for (const sev of SEVERITY_ORDER) {
      const count = counts[sev] || 0
      if (count <= 0) continue
      const dash = (count / total) * circumference
      list.push({ sev, dash, offset, color: SEVERITY_COLORS[sev] })
      offset += dash
    }
    return list
  }, [counts, total, circumference])

  return (
    <div className="dashboard-donut-wrap">
      <svg viewBox="0 0 110 110" width="96" height="96" role="img" aria-label={`Combined batch risk score ${score} of 100`}>
        <circle cx="55" cy="55" r={radius} fill="none" stroke="var(--border-subtle)" strokeWidth="12" />
        {segments.map((seg) => (
          <circle
            key={seg.sev}
            cx="55"
            cy="55"
            r={radius}
            fill="none"
            stroke={seg.color}
            strokeWidth="12"
            strokeDasharray={`${seg.dash} ${circumference - seg.dash}`}
            strokeDashoffset={-seg.offset}
            transform="rotate(-90 55 55)"
          />
        ))}
        <text x="55" y="53" textAnchor="middle" className="donut-score-text">{score}</text>
        <text x="55" y="69" textAnchor="middle" className="donut-score-label">/ 100</text>
      </svg>
      <div className="risk-level-meta">
        <span className="risk-caption">Combined risk</span>
        <span className={`risk-level-badge risk-level-${level}`}>{level}</span>
      </div>
    </div>
  )
}

export function BatchResultsView({
  batchState,
  apiBaseUrl = '',
  maxLlmCallsPerBatch = 40,
  elapsedMs,
  idleSeconds,
  canRetry,
  onSelectFile,
  onStopBatch,
  onRetryBatch,
  onJumpToLines,
  highlightedRange,
}) {
  const [viewMode, setViewMode] = useState('file') // 'file' | 'summary'
  const [fileTab, setFileTab] = useState('findings') // 'trace' | 'findings'
  const [exportError, setExportError] = useState('')

  const sortedFiles = useMemo(
    () => [...batchState.files].sort((a, b) => a.path.localeCompare(b.path)),
    [batchState.files],
  )

  const selectedFile =
    batchState.files.find((f) => f.index === batchState.selectedFileIndex) ||
    batchState.files[0] ||
    null

  // Combined risk rule: aggregate all findings across finished files using computeRiskScore (weighted sum capped at 100)
  const combinedRisk = useMemo(() => {
    const allFindings = batchState.files.flatMap(
      (f) => f.result?.findings || f.reviewState?.liveFindings || [],
    )
    return computeRiskScore(allFindings)
  }, [batchState.files])

  const worstFiles = useMemo(() => {
    return batchState.files
      .filter((f) => f.result)
      .map((f) => ({
        path: f.path,
        count: f.result.findings?.length || 0,
        risk: computeRiskScore(f.result.findings || []).score,
      }))
      .sort((a, b) => b.risk - a.risk || b.count - a.count)
      .slice(0, 5)
  }, [batchState.files])

  async function handleExportCombined(format) {
    setExportError('')
    const resultsPayload = batchState.files
      .filter((f) => f.result)
      .map((f) => ({ path: f.path, result: f.result }))
    if (resultsPayload.length === 0) {
      return
    }
    try {
      const res = await fetch(`${apiBaseUrl}/reports/batch`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ format, results: resultsPayload }),
      })
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`)
      }
      const text = await res.text()
      const ext = format === 'md' ? 'md' : format === 'sarif' ? 'sarif.json' : 'json'
      const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `batch-review.${ext}`
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      URL.revokeObjectURL(url)
    } catch {
      setExportError(`Failed to export combined ${format.toUpperCase()} report.`)
    }
  }

  const totalCallsUsed =
    batchState.batchDone?.llm_calls_used ??
    batchState.files.reduce(
      (sum, f) => sum + (f.result?.llm_calls_used || 0),
      0,
    )

  return (
    <div className="batch-results-layout">
      <aside className="batch-file-tree" aria-label="Batch files">
        <div className="batch-tree-header">
          <strong>Files ({sortedFiles.length})</strong>
          {batchState.status === 'cancelled' && (
            <span className="tag batch-status-skipped">Cancelled</span>
          )}
          <span className="field-hint">
            {formatElapsed(batchState.batchDone?.duration_ms ?? elapsedMs)}
          </span>
        </div>

        <ul className="batch-tree-list">
          {sortedFiles.map((f) => {
            const isSelected = selectedFile?.index === f.index && viewMode === 'file'
            const sevCounts = f.result?.counts_by_severity || {}
            return (
              <li key={f.path}>
                <button
                  type="button"
                  className={`batch-tree-item ${isSelected ? 'active' : ''}`}
                  aria-current={isSelected ? 'true' : undefined}
                  onClick={() => {
                    setViewMode('file')
                    onSelectFile(f.index)
                  }}
                >
                  <div className="batch-tree-item-top">
                    <span className="batch-tree-path">{f.path}</span>
                    <span className={`tag batch-status-${f.status}`}>
                      {f.status}
                    </span>
                  </div>
                  <div className="batch-tree-meta">
                    {f.result?.degraded && <span className="tag tag-unverified">degraded</span>}
                    {(sevCounts.critical || 0) > 0 && <span className="tag">C:{sevCounts.critical}</span>}
                    {(sevCounts.high || 0) > 0 && <span className="tag">H:{sevCounts.high}</span>}
                    {(sevCounts.medium || 0) > 0 && <span className="tag">M:{sevCounts.medium}</span>}
                    {(sevCounts.low || 0) > 0 && <span className="tag">L:{sevCounts.low}</span>}
                  </div>
                </button>
              </li>
            )
          })}
        </ul>
      </aside>

      <div className="batch-detail-pane">
        <div className="results-toolbar">
          <div className="tabs-bar" role="tablist" aria-label="Batch views">
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'summary'}
              className={`tab-btn ${viewMode === 'summary' ? 'active' : ''}`}
              onClick={() => setViewMode('summary')}
            >
              Batch summary
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'file' && fileTab === 'trace'}
              className={`tab-btn ${viewMode === 'file' && fileTab === 'trace' ? 'active' : ''}`}
              onClick={() => {
                setViewMode('file')
                setFileTab('trace')
              }}
            >
              Agent trace
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'file' && fileTab === 'findings'}
              className={`tab-btn ${viewMode === 'file' && fileTab === 'findings' ? 'active' : ''}`}
              onClick={() => {
                setViewMode('file')
                setFileTab('findings')
              }}
            >
              Findings
            </button>
          </div>
        </div>

        {viewMode === 'summary' ? (
          <div className="batch-summary-view">
            <div className="export-toolbar">
              <button
                type="button"
                className="btn-secondary btn-compact"
                disabled={worstFiles.length === 0}
                onClick={() => handleExportCombined('md')}
              >
                Download Markdown
              </button>
              <button
                type="button"
                className="btn-secondary btn-compact"
                disabled={worstFiles.length === 0}
                onClick={() => handleExportCombined('json')}
              >
                Download JSON
              </button>
              <button
                type="button"
                className="btn-secondary btn-compact"
                disabled={worstFiles.length === 0}
                onClick={() => handleExportCombined('sarif')}
              >
                Download SARIF
              </button>
            </div>

            {exportError && (
              <p className="inline-error" role="alert">
                {exportError}
              </p>
            )}

            <div className="summary-strip">
              <div className="summary-dashboard-row">
                <BatchSummaryDonut
                  counts={combinedRisk.counts}
                  total={combinedRisk.total}
                  score={combinedRisk.score}
                  level={combinedRisk.level}
                />
                <div className="summary-dashboard-details">
                  <p className="summary-text">
                    <strong>Total findings:</strong> {combinedRisk.total} ·{' '}
                    <strong>LLM calls:</strong> {totalCallsUsed} /{' '}
                    {maxLlmCallsPerBatch} ·{' '}
                    <strong>Duration:</strong>{' '}
                    {formatElapsed(batchState.batchDone?.duration_ms ?? elapsedMs)}
                  </p>
                  <p className="field-hint">
                    Combined risk score sums weighted severities across all
                    reviewed files (capped at 100).
                  </p>
                </div>
              </div>
            </div>

            {worstFiles.length > 0 && (
              <div className="batch-summary-section">
                <h3>Highest-risk files</h3>
                <ul className="batch-summary-list">
                  {worstFiles.map((wf) => (
                    <li key={wf.path}>
                      <code>{wf.path}</code> — risk {wf.risk}/100 ({wf.count}{' '}
                      finding{wf.count === 1 ? '' : 's'})
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {(batchState.batchDone?.degraded_files?.length > 0 ||
              batchState.batchDone?.failed_files?.length > 0 ||
              batchState.batchDone?.skipped_files?.length > 0 ||
              batchState.preSkipped?.length > 0) && (
              <div className="batch-summary-section">
                <h3>Degraded / Failed / Skipped</h3>
                <ul className="batch-summary-list">
                  {(batchState.batchDone?.degraded_files || []).map((p) => (
                    <li key={`deg-${p}`}>
                      <code>{p}</code>: degraded (partial results)
                    </li>
                  ))}
                  {(batchState.batchDone?.failed_files || []).map((f) => (
                    <li key={`fail-${f.path}`}>
                      <code>{f.path}</code>: failed ({f.message})
                    </li>
                  ))}
                  {(batchState.batchDone?.skipped_files || []).map((s, i) => (
                    <li key={`skip-${s.path}-${i}`}>
                      <code>{s.path}</code>: {s.reason}
                    </li>
                  ))}
                  {(batchState.preSkipped || []).map((s, i) => (
                    <li key={`preskip-${s.path}-${i}`}>
                      <code>{s.path}</code>: {s.reason}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : selectedFile ? (
          fileTab === 'trace' ? (
            <AgentTraceTab
              state={selectedFile.reviewState}
              idleSeconds={idleSeconds}
              canRetry={canRetry}
              onStopClick={onStopBatch}
              onRetryClick={onRetryBatch}
            />
          ) : (
            <FindingsTab
              state={selectedFile.reviewState}
              code={selectedFile.content}
              filename={selectedFile.path}
              isReadOnly={true}
              highlightedRange={highlightedRange}
              onJumpToLines={onJumpToLines}
            />
          )
        ) : (
          <div className="empty-state">
            <p className="empty-title">Select a file from the list</p>
          </div>
        )}
      </div>
    </div>
  )
}
