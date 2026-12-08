import { useMemo, useState } from 'react'
import { applyFixes, buildCombinedPatch, planFixes } from '../lib/applyFixes'
import { buildMarkdownReport } from '../lib/exportReport'
import { groupFindings, sortFindings } from '../lib/findingsOrganizer'
import { buildFixDiff } from '../lib/fixDiff'
import { splitSourceTags } from '../lib/reviewReducer'
import { computeRiskScore, SEVERITY_ORDER } from '../lib/riskScore'
import './FindingsTab.css'

const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info']
const CATEGORIES = ['bug', 'security', 'performance', 'style']

const SEVERITY_META = {
  critical: { label: 'Critical', icon: '!!', className: 'sev-critical', color: 'var(--sev-critical-bg)' },
  high: { label: 'High', icon: '!', className: 'sev-high', color: 'var(--status-danger-solid)' },
  medium: { label: 'Medium', icon: '▲', className: 'sev-medium', color: 'var(--status-warning-dot)' },
  low: { label: 'Low', icon: '•', className: 'sev-low', color: 'var(--border-strong)' },
  info: { label: 'Info', icon: 'i', className: 'sev-info', color: 'var(--brand-primary)' },
}

function formatLineRange(lineStart, lineEnd) {
  if (!lineStart) {
    return 'File-level'
  }
  if (!lineEnd || lineEnd === lineStart) {
    return `Line ${lineStart}`
  }
  return `Lines ${lineStart}-${lineEnd}`
}

function SeverityDonut({ counts, total, score, level }) {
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
      if (count <= 0) {
        continue
      }
      const fraction = count / total
      const dash = fraction * circumference
      list.push({
        sev,
        dash,
        offset,
        color: SEVERITY_META[sev].color,
      })
      offset += dash
    }
    return list
  }, [counts, total, circumference])

  return (
    <div className="dashboard-donut-wrap" aria-label={`Risk score ${score} out of 100`}>
      <svg
        className="dashboard-donut-svg"
        viewBox="0 0 110 110"
        width="96"
        height="96"
        role="img"
        aria-label={`Severity distribution donut: risk score ${score} of 100 (${level})`}
      >
        <circle
          cx="55"
          cy="55"
          r={radius}
          fill="none"
          stroke="var(--border-subtle)"
          strokeWidth="12"
        />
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
        <text
          x="55"
          y="53"
          textAnchor="middle"
          className="donut-score-text"
        >
          {score}
        </text>
        <text
          x="55"
          y="69"
          textAnchor="middle"
          className="donut-score-label"
        >
          / 100
        </text>
      </svg>
      <div className="risk-level-meta">
        <span className="risk-caption">Risk score</span>
        <span className={`risk-level-badge risk-level-${level}`}>{level}</span>
      </div>
    </div>
  )
}

function FindingCard({ finding, code, filename, isSelected, onJumpToLines }) {
  const [fixOpen, setFixOpen] = useState(false)
  const [copiedMode, setCopiedMode] = useState('')

  const sev = SEVERITY_META[finding.severity] || SEVERITY_META.info
  const sources = splitSourceTags(finding.source)

  const diffData = useMemo(() => {
    if (!finding.fixed_code) {
      return null
    }
    return buildFixDiff({
      code,
      lineStart: finding.line_start,
      lineEnd: finding.line_end,
      fixedCode: finding.fixed_code,
      filename,
    })
  }, [code, finding.line_start, finding.line_end, finding.fixed_code, filename])

  async function handleCopyText(event, text, label) {
    event.stopPropagation()
    if (!text) {
      return
    }
    try {
      await navigator.clipboard.writeText(text)
      setCopiedMode(label)
      setTimeout(() => setCopiedMode(''), 1800)
    } catch {
      // Clipboard may be unavailable in restricted contexts
    }
  }

  return (
    <article
      className={`finding-card ${isSelected ? 'finding-card-selected' : ''} ${
        finding.unverified ? 'finding-card-unverified' : ''
      }`}
    >
      <div className="finding-card-top">
        <div className="finding-pills">
          <span className={`severity-pill ${sev.className}`}>
            <span aria-hidden="true">{sev.icon}</span>
            {sev.label}
          </span>
          <span className="tag tag-category">{finding.category}</span>
          {sources.map((src) => (
            <span key={src} className={`tag tag-source tag-source-${src}`}>
              {src}
            </span>
          ))}
          {finding.unverified && (
            <span className="tag tag-unverified">unverified</span>
          )}
        </div>

        <button
          type="button"
          className="line-jump-btn"
          onClick={() => onJumpToLines(finding.line_start, finding.line_end)}
          aria-label={`Highlight ${formatLineRange(finding.line_start, finding.line_end)} in editor`}
        >
          {formatLineRange(finding.line_start, finding.line_end)}
        </button>
      </div>

      <h3 className="finding-title">
        <button
          type="button"
          className="finding-title-btn"
          onClick={() => onJumpToLines(finding.line_start, finding.line_end)}
        >
          {finding.title}
        </button>
      </h3>

      <p className="finding-description">{finding.description}</p>

      <div className="finding-suggestion">
        <strong>Suggestion:</strong> {finding.suggestion}
      </div>

      {finding.fixed_code && diffData && (
        <div className="finding-fix-block">
          <button
            type="button"
            className="fix-toggle-btn"
            aria-expanded={fixOpen}
            onClick={() => setFixOpen((prev) => !prev)}
          >
            {fixOpen ? '▾ Hide suggested fix' : '▸ Suggested fix'}
          </button>

          {fixOpen && (
            <div className="fix-code-wrapper">
              <div className="fix-code-toolbar">
                <span>Before / After diff</span>
                <div className="fix-code-actions">
                  <button
                    type="button"
                    className="copy-btn"
                    onClick={(e) => handleCopyText(e, finding.fixed_code, 'fix')}
                  >
                    {copiedMode === 'fix' ? 'Copied fix' : 'Copy fix'}
                  </button>
                  <button
                    type="button"
                    className="copy-btn"
                    onClick={(e) =>
                      handleCopyText(e, diffData.unifiedPatch, 'patch')
                    }
                  >
                    {copiedMode === 'patch' ? 'Copied patch' : 'Copy as patch'}
                  </button>
                </div>
              </div>
              <pre className="fix-code-pre fix-diff-pre">
                <code>
                  {diffData.beforeLines.map((line) => (
                    <span
                      key={`before-${line.lineNumber}`}
                      className="diff-line diff-line-removed"
                    >
                      {`- ${line.text}\n`}
                    </span>
                  ))}
                  {diffData.afterLines.map((line, idx) => (
                    <span
                      key={`after-${idx}`}
                      className="diff-line diff-line-added"
                    >
                      {`+ ${line.text}\n`}
                    </span>
                  ))}
                </code>
              </pre>
            </div>
          )}
        </div>
      )}
    </article>
  )
}

export function FindingsTab({
  state,
  code = '',
  filename = 'snippet.py',
  isReadOnly = false,
  highlightedRange,
  selectedFindingId,
  onJumpToLines,
  onReplaceEditorCode,
}) {
  const [selectedSeverities, setSelectedSeverities] = useState([])
  const [selectedCategories, setSelectedCategories] = useState([])
  const [searchText, setSearchText] = useState('')
  const [groupBy, setGroupBy] = useState('none')
  const [sortBy, setSortBy] = useState('severity')
  const [copiedMarkdown, setCopiedMarkdown] = useState(false)
  const [previewOpen, setPreviewOpen] = useState(false)
  const [confirmReplace, setConfirmReplace] = useState(false)
  const [copiedFixedFile, setCopiedFixedFile] = useState(false)

  const result = state.result
  const showingUnverified = !result && state.liveFindings.length > 0
  const findings = useMemo(
    () => result?.findings || state.liveFindings || [],
    [result, state.liveFindings],
  )

  const riskSummary = useMemo(() => computeRiskScore(findings), [findings])
  const fixPlan = useMemo(() => planFixes(code, findings), [code, findings])
  const fixedFileText = useMemo(
    () => applyFixes(code, fixPlan.applicable),
    [code, fixPlan.applicable],
  )
  const combinedPatch = useMemo(
    () => buildCombinedPatch(code, findings, filename),
    [code, findings, filename],
  )
  const canApplyFixes =
    fixPlan.applicable.length > 0 && !(isReadOnly && !code)

  const filteredFindings = useMemo(() => {
    const query = searchText.trim().toLowerCase()
    const filtered = findings.filter((item) => {
      if (
        selectedSeverities.length > 0 &&
        !selectedSeverities.includes(item.severity)
      ) {
        return false
      }
      if (
        selectedCategories.length > 0 &&
        !selectedCategories.includes(item.category)
      ) {
        return false
      }
      if (query) {
        const haystack = [
          item.title,
          item.description,
          item.suggestion,
          item.source,
          item.category,
        ]
          .join(' ')
          .toLowerCase()
        if (!haystack.includes(query)) {
          return false
        }
      }
      return true
    })
    return sortFindings(filtered, sortBy)
  }, [findings, selectedSeverities, selectedCategories, searchText, sortBy])

  const groupedFindings = useMemo(
    () => groupFindings(filteredFindings, groupBy),
    [filteredFindings, groupBy],
  )

  if (state.status === 'idle') {
    return (
      <div className="empty-state">
        <p className="empty-title">No findings yet</p>
        <p className="empty-subtitle">
          Click <strong>Run review</strong> or load a recorded demo to inspect
          categorized findings, source tags, and suggested fixes.
        </p>
      </div>
    )
  }

  if (state.status === 'running' && findings.length === 0) {
    return (
      <div className="empty-state">
        <p className="empty-title">Review in progress...</p>
        <p className="empty-subtitle">
          Specialist agents are analyzing the code. Findings will appear as they
          stream in.
        </p>
        <div className="skeleton-stack" aria-hidden="true">
          <div className="skeleton-line skeleton-line-medium" />
          <div className="skeleton-line" />
          <div className="skeleton-line skeleton-line-short" />
        </div>
      </div>
    )
  }

  function toggleItem(list, setList, value) {
    setList(
      list.includes(value)
        ? list.filter((x) => x !== value)
        : [...list, value],
    )
  }

  const hasActiveFilters =
    selectedSeverities.length > 0 ||
    selectedCategories.length > 0 ||
    searchText.trim().length > 0

  const sevCounts = result?.counts_by_severity || riskSummary.counts
  const catCounts = result?.counts_by_category || {}
  const verifyMeta = state.verifyMeta
  const exportDisabled = findings.length === 0

  async function handleCopyMarkdown() {
    if (exportDisabled) {
      return
    }
    const markdown = buildMarkdownReport({
      filename,
      result,
      findings,
    })
    try {
      await navigator.clipboard.writeText(markdown)
      setCopiedMarkdown(true)
      setTimeout(() => setCopiedMarkdown(false), 1800)
    } catch {
      // Clipboard may be unavailable in restricted contexts
    }
  }

  function handleDownloadJson() {
    if (exportDisabled) {
      return
    }
    const payload = result || {
      findings,
      summary: 'Partial unverified findings export.',
      counts_by_severity: {},
      counts_by_category: {},
      degraded: false,
      failed_agents: [],
      warnings: (state.warnings || []).map((w) => w.message),
    }
    const blob = new Blob([JSON.stringify(payload, null, 2)], {
      type: 'application/json',
    })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${(filename || 'review').replace(/[^\w.-]+/g, '_')}-report.json`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }

  function handleDownloadPatch() {
    if (!combinedPatch) {
      return
    }
    try {
      const blob = new Blob([combinedPatch], { type: 'text/plain;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `${(filename || 'review').replace(/[^\w.-]+/g, '_')}.patch`
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      URL.revokeObjectURL(url)
    } catch {
      // Download may be unavailable in restricted contexts
    }
  }

  async function handleCopyFixedFile() {
    try {
      await navigator.clipboard.writeText(fixedFileText)
      setCopiedFixedFile(true)
      setTimeout(() => setCopiedFixedFile(false), 1800)
    } catch {
      // Clipboard may be unavailable
    }
  }

  function handleDownloadFixedFile() {
    try {
      const blob = new Blob([fixedFileText], { type: 'text/plain;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = filename || 'fixed_snippet.py'
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      URL.revokeObjectURL(url)
    } catch {
      // Download may be unavailable
    }
  }

  return (
    <div className="findings-container">
      <div className="export-toolbar" aria-label="Export findings">
        <button
          type="button"
          className="btn-secondary btn-compact"
          disabled={exportDisabled}
          onClick={handleCopyMarkdown}
        >
          {copiedMarkdown ? 'Copied Markdown' : 'Copy report as Markdown'}
        </button>
        <button
          type="button"
          className="btn-secondary btn-compact"
          disabled={exportDisabled}
          onClick={handleDownloadJson}
        >
          Download JSON
        </button>
        <button
          type="button"
          className="btn-secondary btn-compact"
          disabled={!combinedPatch || (isReadOnly && !code)}
          onClick={handleDownloadPatch}
        >
          Download patch
        </button>
        <button
          type="button"
          className="btn-secondary btn-compact"
          disabled={!canApplyFixes}
          onClick={() => {
            setPreviewOpen((prev) => !prev)
            setConfirmReplace(false)
          }}
        >
          Apply all safe fixes
        </button>
      </div>

      {previewOpen && (
        <section
          className="fix-preview-panel"
          role="region"
          aria-label="Safe fixes preview"
        >
          <div className="fix-preview-header">
            <strong>Safe fixes preview</strong>
            <button
              type="button"
              className="btn-secondary btn-compact"
              onClick={() => {
                setPreviewOpen(false)
                setConfirmReplace(false)
              }}
            >
              Close preview
            </button>
          </div>
          <p className="fix-preview-counts">
            Applied: <strong>{fixPlan.applicable.length}</strong> · Conflicting:{' '}
            <strong>{fixPlan.conflicts.length}</strong> · Skipped:{' '}
            <strong>{fixPlan.skipped.length}</strong>
          </p>
          <div className="banner banner-warning fix-preview-warning" role="alert">
            Fixes are suggested by an AI and unverified, review before use
          </div>
          <pre className="fix-code-pre fix-diff-pre">
            <code>{combinedPatch || fixedFileText}</code>
          </pre>
          <div className="fix-preview-actions">
            <button
              type="button"
              className="btn-secondary btn-compact"
              onClick={handleCopyFixedFile}
            >
              {copiedFixedFile ? 'Copied fixed file' : 'Copy fixed file'}
            </button>
            <button
              type="button"
              className="btn-secondary btn-compact"
              onClick={handleDownloadFixedFile}
            >
              Download fixed file
            </button>
            {!isReadOnly && onReplaceEditorCode && (
              confirmReplace ? (
                <div className="fix-confirm-row">
                  <button
                    type="button"
                    className="btn-danger btn-compact"
                    onClick={() => {
                      onReplaceEditorCode(fixedFileText)
                      setConfirmReplace(false)
                      setPreviewOpen(false)
                    }}
                  >
                    Confirm replace
                  </button>
                  <button
                    type="button"
                    className="btn-secondary btn-compact"
                    onClick={() => setConfirmReplace(false)}
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  className="btn-primary btn-compact"
                  onClick={() => setConfirmReplace(true)}
                >
                  Replace editor content
                </button>
              )
            )}
          </div>
        </section>
      )}

      {result?.degraded && (
        <div className="banner banner-degraded" role="alert">
          <div className="banner-degraded-title">
            ▲ Partial review (degraded)
          </div>
          <p className="banner-degraded-text">
            Some agents did not complete:{' '}
            <strong>
              {(result.failed_agents || []).length > 0
                ? result.failed_agents.join(', ')
                : 'unknown'}
            </strong>
            . Static analysis findings are still included.
          </p>
        </div>
      )}

      {showingUnverified && (
        <div className="banner banner-neutral" role="status">
          {state.status === 'cancelled'
            ? 'Review cancelled — showing unverified findings received before cancellation.'
            : state.status === 'error'
              ? 'Review stopped with an error — showing unverified findings received so far.'
              : 'Streaming unverified specialist findings — the verifier will deduplicate and finalize them shortly.'}
        </div>
      )}

      {(result || findings.length > 0) && (
        <div className="summary-strip" aria-label="Review summary">
          <div className="summary-dashboard-row">
            <SeverityDonut
              counts={riskSummary.counts}
              total={riskSummary.total}
              score={riskSummary.score}
              level={riskSummary.level}
            />

            <div className="summary-dashboard-details">
              <div className="summary-counts-row">
                <div className="summary-total">
                  <span className="summary-number">{findings.length}</span>
                  <span className="summary-label">Total findings</span>
                </div>

                <div className="summary-badges">
                  {(sevCounts.critical || 0) > 0 && (
                    <span className="severity-pill sev-critical">
                      !! Critical: {sevCounts.critical}
                    </span>
                  )}
                  <span className="severity-pill sev-high">
                    ! High: {sevCounts.high || 0}
                  </span>
                  <span className="severity-pill sev-medium">
                    ▲ Medium: {sevCounts.medium || 0}
                  </span>
                  <span className="severity-pill sev-low">
                    • Low: {sevCounts.low || 0}
                  </span>
                  {(sevCounts.info || 0) > 0 && (
                    <span className="severity-pill sev-info">
                      i Info: {sevCounts.info}
                    </span>
                  )}
                </div>
              </div>

              <div className="summary-categories">
                {CATEGORIES.map((cat) => (
                  <span key={cat} className="cat-stat">
                    {cat}: <strong>{catCounts[cat] || 0}</strong>
                  </span>
                ))}
              </div>

              {verifyMeta && (
                <p className="verify-note">
                  Verifier merged {verifyMeta.merged_count ?? 0} duplicate
                  {verifyMeta.merged_count === 1 ? '' : 's'}, dropped{' '}
                  {verifyMeta.dropped_count ?? 0}.
                </p>
              )}

              {result?.summary && (
                <p className="summary-text">{result.summary}</p>
              )}
            </div>
          </div>
        </div>
      )}

      <div className="filters-bar" role="region" aria-label="Filter findings">
        <div className="filters-top-row">
          <input
            type="search"
            className="text-input search-input"
            aria-label="Search findings"
            placeholder="Search title, description, or source..."
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
          />

          <div className="organize-controls">
            <select
              className="select-input organize-select"
              aria-label="Group findings by"
              value={groupBy}
              onChange={(e) => setGroupBy(e.target.value)}
            >
              <option value="none">Group: None</option>
              <option value="severity">Group: Severity</option>
              <option value="category">Group: Category</option>
              <option value="source">Group: Source</option>
            </select>

            <select
              className="select-input organize-select"
              aria-label="Sort findings by"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
            >
              <option value="severity">Sort: Severity</option>
              <option value="line">Sort: Line</option>
              <option value="category">Sort: Category</option>
            </select>
          </div>
        </div>

        <div className="chip-groups">
          <div className="chip-row" role="group" aria-label="Filter by severity">
            {SEVERITIES.map((sev) => {
              const active = selectedSeverities.includes(sev)
              return (
                <button
                  key={sev}
                  type="button"
                  className={`filter-chip ${active ? 'active' : ''}`}
                  aria-pressed={active}
                  onClick={() =>
                    toggleItem(selectedSeverities, setSelectedSeverities, sev)
                  }
                >
                  {sev}
                </button>
              )
            })}
          </div>

          <div className="chip-row" role="group" aria-label="Filter by category">
            {CATEGORIES.map((cat) => {
              const active = selectedCategories.includes(cat)
              return (
                <button
                  key={cat}
                  type="button"
                  className={`filter-chip ${active ? 'active' : ''}`}
                  aria-pressed={active}
                  onClick={() =>
                    toggleItem(selectedCategories, setSelectedCategories, cat)
                  }
                >
                  {cat}
                </button>
              )
            })}
          </div>
        </div>

        {hasActiveFilters && (
          <button
            type="button"
            className="reset-filters-btn"
            onClick={() => {
              setSelectedSeverities([])
              setSelectedCategories([])
              setSearchText('')
            }}
          >
            Reset filters
          </button>
        )}
      </div>

      {findings.length === 0 ? (
        <div className="empty-state">
          <p className="empty-title">No issues found</p>
          <p className="empty-subtitle">
            All static checks and specialist agents passed cleanly.
          </p>
        </div>
      ) : filteredFindings.length === 0 ? (
        <div className="empty-state">
          <p className="empty-title">No matching findings</p>
          <p className="empty-subtitle">
            Try clearing some severity/category filters or changing your search
            query.
          </p>
        </div>
      ) : (
        <div className="findings-groups">
          {groupedFindings.map((group) => (
            <div key={group.key} className="findings-group">
              {groupBy !== 'none' && (
                <h3 className="findings-group-heading">
                  <span>{group.label}</span>
                  <span className="tab-count">{group.items.length}</span>
                </h3>
              )}
              <div className="findings-list">
                {group.items.map((finding, idx) => {
                  const isCardSelected =
                    (selectedFindingId && finding.id === selectedFindingId) ||
                    (highlightedRange?.start != null &&
                      highlightedRange.start === finding.line_start)
                  return (
                    <FindingCard
                      key={finding.id || `${group.key}-finding-${idx}`}
                      finding={finding}
                      code={code}
                      filename={filename}
                      isSelected={Boolean(isCardSelected)}
                      onJumpToLines={onJumpToLines}
                    />
                  )
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
