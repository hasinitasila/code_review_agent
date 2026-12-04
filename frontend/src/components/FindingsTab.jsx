import { useMemo, useState } from 'react'
import { buildMarkdownReport } from '../lib/exportReport'
import { splitSourceTags } from '../lib/reviewReducer'

const SEVERITIES = ['critical', 'high', 'medium', 'low', 'info']
const CATEGORIES = ['bug', 'security', 'performance', 'style']

const SEVERITY_META = {
  critical: { label: 'Critical', icon: '!!', className: 'sev-critical' },
  high: { label: 'High', icon: '!', className: 'sev-high' },
  medium: { label: 'Medium', icon: '▲', className: 'sev-medium' },
  low: { label: 'Low', icon: '•', className: 'sev-low' },
  info: { label: 'Info', icon: 'i', className: 'sev-info' },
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

function FindingCard({ finding, isSelected, onJumpToLines }) {
  const [fixOpen, setFixOpen] = useState(false)
  const [copied, setCopied] = useState(false)

  const sev = SEVERITY_META[finding.severity] || SEVERITY_META.info
  const sources = splitSourceTags(finding.source)

  async function handleCopyFix(event) {
    event.stopPropagation()
    if (!finding.fixed_code) {
      return
    }
    try {
      await navigator.clipboard.writeText(finding.fixed_code)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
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

      {finding.fixed_code && (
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
                <span>Suggested replacement</span>
                <button
                  type="button"
                  className="copy-btn"
                  onClick={handleCopyFix}
                >
                  {copied ? 'Copied' : 'Copy'}
                </button>
              </div>
              <pre className="fix-code-pre">
                <code>{finding.fixed_code}</code>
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
  filename = 'snippet.py',
  highlightedRange,
  onJumpToLines,
}) {
  const [selectedSeverities, setSelectedSeverities] = useState([])
  const [selectedCategories, setSelectedCategories] = useState([])
  const [searchText, setSearchText] = useState('')
  const [copiedMarkdown, setCopiedMarkdown] = useState(false)

  const result = state.result
  const showingUnverified = !result && state.liveFindings.length > 0
  const findings = useMemo(
    () => result?.findings || state.liveFindings || [],
    [result, state.liveFindings],
  )

  const filteredFindings = useMemo(() => {
    const query = searchText.trim().toLowerCase()
    return findings.filter((item) => {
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
  }, [findings, selectedSeverities, selectedCategories, searchText])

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

  const sevCounts = result?.counts_by_severity || {}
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
      </div>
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

      {result && (
        <div className="summary-strip" aria-label="Review summary">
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

          {result.summary && <p className="summary-text">{result.summary}</p>}
        </div>
      )}

      <div className="filters-bar" role="region" aria-label="Filter findings">
        <input
          type="search"
          className="text-input search-input"
          aria-label="Search findings"
          placeholder="Search title, description, or source..."
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
        />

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
        <div className="findings-list">
          {filteredFindings.map((finding, idx) => (
            <FindingCard
              key={finding.id || `finding-${idx}`}
              finding={finding}
              isSelected={
                highlightedRange?.start != null &&
                highlightedRange.start === finding.line_start
              }
              onJumpToLines={onJumpToLines}
            />
          ))}
        </div>
      )}
    </div>
  )
}
