import { useEffect, useMemo, useRef, useState } from 'react'
import { applyFixes, buildCombinedPatch, planFixes } from '../lib/applyFixes'
import { buildMarkdownReport } from '../lib/exportReport'
import {
  filterFindings,
  groupFindings,
  sortFindings,
} from '../lib/findingsOrganizer'
import { computeRiskScore } from '../lib/riskScore'
import { FindingDetail } from './findings/FindingDetail'
import { FindingList } from './findings/FindingList'
import { FindingsFilters } from './findings/FindingsFilters'
import { AgentTraceTab } from './AgentTraceTab'
import { Popover } from './ui/Popover'
import { SeverityDonut } from './findings/SeverityDonut'
import { CATEGORIES } from './findings/severityMeta'
import { UncertainFindingsSection } from './findings/UncertainFindingsSection'
import './FindingsTab.css'

const findingIdentity = (finding, filename) => finding.id || `${finding.file || filename}:${finding.line_start}:${finding.title}`

export function FindingsTab({
  state,
  code = '',
  filename = 'snippet.py',
  theme = 'light',
  isReadOnly = false,
  highlightedRange,
  selectedFindingId,
  onJumpToLines,
  onReplaceEditorCode,
  onEditCode,
  onClearSelectedFinding,
  runError = '',
  idleSeconds = 0,
  canRetry = false,
  onStopReview,
  onRetryReview,
  onNewReview,
}) {
  const [selectedSeverities, setSelectedSeverities] = useState([])
  const [selectedCategories, setSelectedCategories] = useState([])
  const [selectedTag, setSelectedTag] = useState('all')
  const [sourceType, setSourceType] = useState('all')
  const [verdict, setVerdict] = useState('all')
  const [selectedFile, setSelectedFile] = useState('all')
  const [searchText, setSearchText] = useState('')
  const [groupBy, setGroupBy] = useState('none')
  const [sortBy, setSortBy] = useState('severity')
  const [activeFindingId, setActiveFindingId] = useState(null)
  const [railCollapsed, setRailCollapsed] = useState(false)
  const [density, setDensity] = useState(() => { try { return window.localStorage.getItem('codereview_density') || 'comfortable' } catch { return 'comfortable' } })
  const [showDismissed, setShowDismissed] = useState(false)
  const [onlyFixable, setOnlyFixable] = useState(false)
  const [dismissedState, setDismissedState] = useState(() => ({
    key: `codereview-dismissed:${state.result?.id || state.result?.review_id || `${filename}-${state.result?.duration_ms || 'current'}`}`,
    ids: (() => {
      const key = `codereview-dismissed:${state.result?.id || state.result?.review_id || `${filename}-${state.result?.duration_ms || 'current'}`}`
      try { return JSON.parse(window.localStorage.getItem(key) || '[]') } catch { return [] }
    })(),
  }))
  const [dismissToast, setDismissToast] = useState(null)
  const [traceOpen, setTraceOpen] = useState(false)
  const selectedRowId = useRef(null)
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
  const uncertainFindings = useMemo(
    () => result?.uncertain_findings || [],
    [result],
  )
  const dismissalKey = `codereview-dismissed:${state.result?.id || state.result?.review_id || `${filename}-${state.result?.duration_ms || 'current'}`}`
  const dismissedIds = dismissedState.key === dismissalKey ? dismissedState.ids : (() => {
    try { return JSON.parse(window.localStorage.getItem(dismissalKey) || '[]') } catch { return [] }
  })()
  const activeFindings = useMemo(() => findings.filter((finding) => showDismissed || !dismissedIds.includes(findingIdentity(finding, filename))), [findings, dismissedIds, showDismissed, filename])

  const availableTags = useMemo(() => {
    const set = new Set()
    for (const f of findings) {
      for (const t of f.tags || []) {
        set.add(t)
      }
    }
    return Array.from(set).sort()
  }, [findings])

  const availableFiles = useMemo(() => {
    const set = new Set()
    for (const f of findings) {
      if (f.file) {
        set.add(f.file)
      }
    }
    return Array.from(set).sort()
  }, [findings])

  const riskSummary = useMemo(() => computeRiskScore(activeFindings), [activeFindings])
  const fixPlan = useMemo(() => planFixes(code, activeFindings), [code, activeFindings])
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
    const eligible = onlyFixable ? activeFindings.filter((finding) => finding.fixed_code && finding.fix_validated !== false) : activeFindings
    const filtered = filterFindings(eligible, {
      severities: selectedSeverities,
      categories: selectedCategories,
      tags: selectedTag === 'all' ? [] : [selectedTag],
      sourceType,
      verdict,
      file: selectedFile,
      searchText,
    })
    return sortFindings(filtered, sortBy)
  }, [
    activeFindings,
    selectedSeverities,
    selectedCategories,
    selectedTag,
    sourceType,
    verdict,
    selectedFile,
    searchText,
    sortBy,
    onlyFixable,
  ])

  const groupedFindings = useMemo(
    () => groupFindings(filteredFindings, groupBy),
    [filteredFindings, groupBy],
  )

  const resolvedSelectedFinding = useMemo(() => {
    if (filteredFindings.length === 0) {
      return null
    }
    const targetId = selectedFindingId || activeFindingId
    if (!targetId) {
      return null
    }
    return filteredFindings.find((f) => f.id === targetId) || null
  }, [filteredFindings, selectedFindingId, activeFindingId])

  useEffect(() => {
    if (!resolvedSelectedFinding) return undefined
    function handleFindingKeys(event) {
      const target = event.target
      if ((target instanceof HTMLElement && (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))) || event.metaKey || event.ctrlKey || event.altKey) return
      if (event.key === 'Escape') {
        event.preventDefault()
        setActiveFindingId(null)
        onClearSelectedFinding?.()
        requestAnimationFrame(() => [...document.querySelectorAll('[data-finding-id]')].find((row) => row.dataset.findingId === String(selectedRowId.current || ''))?.focus())
      } else if (event.key === 'j' || event.key === 'ArrowDown' || event.key === 'k' || event.key === 'ArrowUp') {
        event.preventDefault()
        const current = filteredFindings.findIndex((item) => item.id === resolvedSelectedFinding.id)
        const delta = event.key === 'j' || event.key === 'ArrowDown' ? 1 : -1
        const next = filteredFindings[(current + delta + filteredFindings.length) % filteredFindings.length]
        if (next) setActiveFindingId(next.id)
      }
    }
    window.addEventListener('keydown', handleFindingKeys)
    return () => window.removeEventListener('keydown', handleFindingKeys)
  }, [resolvedSelectedFinding, filteredFindings, onClearSelectedFinding])

  function applyOneFix(finding) {
    if (!finding || finding.fix_validated === false || !finding.fixed_code || !code || !onReplaceEditorCode) return
    if (!window.confirm(`Apply the suggested fix for “${finding.title || 'this finding'}”? Review the change before using it.`)) return
    const plan = planFixes(code, [finding])
    if (plan.applicable.length) onReplaceEditorCode(applyFixes(code, plan.applicable))
  }

  function persistDismissals(nextIds) {
    setDismissedState({ key: dismissalKey, ids: nextIds })
    try { window.localStorage.setItem(dismissalKey, JSON.stringify(nextIds)) } catch { /* Storage may be disabled. */ }
  }

  function dismissFinding(finding) {
    const id = findingIdentity(finding, filename)
    const nextIds = [...new Set([...dismissedIds, id])]
    persistDismissals(nextIds)
    setDismissToast({ id, title: finding.title })
    const currentIndex = filteredFindings.findIndex((item) => item.id === finding.id)
    const nextFinding = filteredFindings[currentIndex + 1] || filteredFindings[currentIndex - 1]
    setActiveFindingId(nextFinding?.id || null)
    onClearSelectedFinding?.()
  }

  function undoDismiss() {
    if (!dismissToast) return
    persistDismissals(dismissedIds.filter((id) => id !== dismissToast.id))
    setDismissToast(null)
  }

  function selectFinding(finding, rowElement = null) {
    selectedRowId.current = finding.id
    if (rowElement) selectedRowId.current = finding.id
    setActiveFindingId(finding.id || null)
    onClearSelectedFinding?.()
  }

  function returnToFindings() {
    setActiveFindingId(null)
    onClearSelectedFinding?.()
    requestAnimationFrame(() => [...document.querySelectorAll('[data-finding-id]')].find((row) => row.dataset.findingId === String(selectedRowId.current || ''))?.focus())
  }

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
    selectedTag !== 'all' ||
    sourceType !== 'all' ||
    verdict !== 'all' ||
    selectedFile !== 'all' ||
    onlyFixable ||
    showDismissed ||
    searchText.trim().length > 0

  const sevCounts = riskSummary.counts
  const catCounts = activeFindings.reduce((counts, finding) => { counts[finding.category] = (counts[finding.category] || 0) + 1; return counts }, {})
  const verifyMeta = state.verifyMeta
  const exportDisabled = activeFindings.length === 0
  const coverage = result?.coverage

  async function handleCopyMarkdown() {
    if (exportDisabled) {
      return
    }
    const markdown = buildMarkdownReport({
      filename,
      result,
      findings: activeFindings,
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
    <div className={`findings-container density-${density} ${resolvedSelectedFinding ? 'finding-detail-open' : ''}`}>
      {runError && <p className="inline-error" role="alert">{runError}</p>}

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

      {coverage?.truncated && (
        <div className="banner banner-amber" role="status">
          Coverage notice: reviewed {coverage.chunks_reviewed} of{' '}
          {coverage.chunks_total} chunks ({coverage.chars_reviewed.toLocaleString()}{' '}
          of {coverage.chars_total.toLocaleString()} chars).
        </div>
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
              <div className="review-meta-line">{state.sourceLabel || 'Review'} · {filename}{result?.duration_ms != null ? ` · ${(result.duration_ms / 1000).toFixed(1)}s` : ''}{result?.llm_calls_used != null ? ` · ${result.llm_calls_used} model calls` : ''}</div>
              <div className="summary-counts-row">
                <div className="summary-total">
                  <span className="summary-number">{activeFindings.length}</span>
                  <span className="summary-label">Total findings</span>
                </div>

                <div className="summary-badges">
                  {Object.entries({ critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low', info: 'Info' }).map(([severity, label]) => <button key={severity} type="button" className={`severity-pill sev-${severity} ${selectedSeverities.includes(severity) ? 'active' : ''}`} aria-label={severity} aria-pressed={selectedSeverities.includes(severity)} onClick={() => toggleItem(selectedSeverities, setSelectedSeverities, severity)}>{label} {sevCounts[severity] || 0}</button>)}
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
            <div className="findings-overview-actions">
              <Popover label="Export findings" trigger="Export ▾"><button type="button" disabled={exportDisabled} title={exportDisabled ? 'There are no visible findings to export' : 'Copy a Markdown report'} onClick={handleCopyMarkdown}>{copiedMarkdown ? 'Copied Markdown' : 'Copy report as Markdown'}</button><button type="button" disabled={exportDisabled} title={exportDisabled ? 'There are no visible findings to export' : 'Download findings as JSON'} onClick={handleDownloadJson}>Download JSON</button><button type="button" disabled={!combinedPatch || (isReadOnly && !code)} title={!combinedPatch ? 'No suggested patch is available' : isReadOnly && !code ? 'Source not stored; cannot build a patch for this saved review' : 'Download suggested patch'} onClick={handleDownloadPatch}>Download patch</button></Popover>
              <button type="button" className="btn-primary btn-compact" disabled={!canApplyFixes} title={!canApplyFixes ? isReadOnly && !code ? "Source not stored; can't apply fixes to a saved review" : 'No validated safe fixes are available' : 'Preview and apply validated safe fixes'} onClick={() => setPreviewOpen((prev) => !prev)}>Apply safe fixes</button>
              {!isReadOnly && <button type="button" className="btn-secondary btn-compact" onClick={onEditCode}>Edit code & re-run</button>}
              <button type="button" className="btn-secondary btn-compact" onClick={() => setTraceOpen(true)}>View agent trace</button>
              {!isReadOnly && <button type="button" className="btn-secondary btn-compact findings-new-review" onClick={onNewReview}>New review</button>}
            </div>
          </div>
        </div>
      )}

      <FindingsFilters
        searchText={searchText}
        onSearchTextChange={setSearchText}
        groupBy={groupBy}
        onGroupByChange={setGroupBy}
        sortBy={sortBy}
        onSortByChange={setSortBy}
        selectedSeverities={selectedSeverities}
        onToggleSeverity={(sev) =>
          toggleItem(selectedSeverities, setSelectedSeverities, sev)
        }
        selectedCategories={selectedCategories}
        onToggleCategory={(cat) =>
          toggleItem(selectedCategories, setSelectedCategories, cat)
        }
        selectedTag={selectedTag}
        onTagChange={setSelectedTag}
        availableTags={availableTags}
        sourceType={sourceType}
        onSourceTypeChange={setSourceType}
        verdict={verdict}
        onVerdictChange={setVerdict}
        selectedFile={selectedFile}
        onFileChange={setSelectedFile}
        availableFiles={availableFiles}
        hasActiveFilters={hasActiveFilters}
        onlyFixable={onlyFixable}
        onOnlyFixableChange={setOnlyFixable}
        showDismissed={showDismissed}
        onShowDismissedChange={setShowDismissed}
        onResetFilters={() => {
          setSelectedSeverities([])
          setSelectedCategories([])
          setSelectedTag('all')
          setSourceType('all')
          setVerdict('all')
          setSelectedFile('all')
          setSearchText('')
          setOnlyFixable(false)
          setShowDismissed(false)
        }}
        density={density}
        onDensityChange={(value) => { setDensity(value); try { window.localStorage.setItem('codereview_density', value); document.documentElement.dataset.density = value } catch { /* Storage can be disabled. */ } }}
      />

      {findings.length === 0 ? (
        <div className="empty-state">
          <p className="empty-title">No issues found</p>
          <p className="empty-subtitle">
            All static checks and specialist agents passed cleanly.
          </p>
        </div>
      ) : filteredFindings.length === 0 ? (
        <div className="empty-state">
          <p className="empty-title">{activeFindings.length === 0 ? 'All findings are dismissed' : 'No results match your filters'}</p>
          <p className="empty-subtitle">
            {activeFindings.length === 0 ? 'Show dismissed findings to review or restore them.' : 'Clear filters or change your search to see more findings.'}
          </p>
          {activeFindings.length === 0 && <button type="button" className="btn-secondary btn-compact" onClick={() => setShowDismissed(true)}>Show dismissed</button>}
          {hasActiveFilters && <button type="button" className="btn-secondary btn-compact" onClick={() => { setSelectedSeverities([]); setSelectedCategories([]); setSelectedTag('all'); setSourceType('all'); setVerdict('all'); setSelectedFile('all'); setSearchText(''); setOnlyFixable(false) }}>Clear filters</button>}
        </div>
      ) : (
        <div className={`findings-split-layout ${resolvedSelectedFinding ? 'has-selected-finding' : ''}`}>
          {resolvedSelectedFinding ? <aside className={`finding-rail ${railCollapsed ? 'is-collapsed' : ''}`} aria-label="Findings navigation">
            <div className="finding-rail-header"><button type="button" className="btn-secondary btn-compact finding-rail-back" onClick={returnToFindings}>← All findings</button><button type="button" className="icon-btn" aria-label={railCollapsed ? 'Expand findings rail' : 'Collapse findings rail'} title={railCollapsed ? 'Expand findings rail' : 'Collapse findings rail'} onClick={() => setRailCollapsed((value) => !value)}>{railCollapsed ? '›' : '‹'}</button></div>
            {filteredFindings.map((item) => <button key={item.id || `${item.title}-${item.line_start}`} type="button" data-finding-id={item.id} className={`finding-rail-item ${item.id === resolvedSelectedFinding.id ? 'active' : ''}`} aria-label={`${item.severity || 'info'}: ${item.title || 'Untitled finding'}, line ${item.line_start || 'unknown'}`} aria-current={item.id === resolvedSelectedFinding.id ? 'true' : undefined} onClick={() => selectFinding(item)}><span className={`rail-severity-dot sev-dot-${item.severity || 'info'}`} /><span>{(item.title || 'Untitled finding').slice(0, 36)}{(item.title || '').length > 36 ? '…' : ''}</span><small>{item.line_start || '—'}</small></button>)}
          </aside> : <FindingList
            groupedFindings={groupedFindings}
            groupBy={groupBy}
            filename={filename}
            selectedId={resolvedSelectedFinding?.id || null}
            highlightedRange={highlightedRange}
            onSelectFinding={(item, rowElement) => {
              selectFinding(item, rowElement)
              if (item.line_start) {
                onJumpToLines?.(item.line_start, item.line_end)
              }
            }}
            onJumpToLines={onJumpToLines}
          />}
          {resolvedSelectedFinding && <FindingDetail
            finding={resolvedSelectedFinding}
            code={code}
            filename={filename}
            theme={theme}
            onJumpToLines={onJumpToLines}
            onBack={returnToFindings}
            findingIndex={filteredFindings.findIndex((item) => item.id === resolvedSelectedFinding.id)}
            findingCount={filteredFindings.length}
            onPrevious={() => { const index = filteredFindings.findIndex((item) => item.id === resolvedSelectedFinding.id); setActiveFindingId(filteredFindings[(index - 1 + filteredFindings.length) % filteredFindings.length]?.id) }}
            onNext={() => { const index = filteredFindings.findIndex((item) => item.id === resolvedSelectedFinding.id); setActiveFindingId(filteredFindings[(index + 1) % filteredFindings.length]?.id) }}
            onApplyFix={isReadOnly ? undefined : applyOneFix}
            onDismiss={dismissFinding}
          />}
        </div>
      )}

      {dismissToast && <div className="dismiss-toast" role="status"><span>Dismissed “{dismissToast.title || 'finding'}”</span><button type="button" onClick={undoDismiss}>Undo</button></div>}

      {traceOpen && <div className="trace-drawer-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setTraceOpen(false) }}><aside className="trace-drawer" role="dialog" aria-modal="true" aria-label="Agent trace"><header><div><p className="eyebrow">Review diagnostics</p><h2>Agent trace</h2></div><button type="button" className="icon-btn" aria-label="Close agent trace" onClick={() => setTraceOpen(false)}>×</button></header><AgentTraceTab state={state} idleSeconds={idleSeconds} canRetry={canRetry} onStopClick={onStopReview} onRetryClick={onRetryReview} /></aside></div>}

      <UncertainFindingsSection
        uncertainFindings={uncertainFindings}
        filename={filename}
        onJumpToLines={onJumpToLines}
      />
    </div>
  )
}
