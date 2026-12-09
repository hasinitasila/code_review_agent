import { useEffect, useRef, useState } from 'react'
import { compareReviews } from '../lib/compareReviews'
import './HistoryDrawer.css'

function formatTimestamp(iso) {
  if (!iso) {
    return ''
  }
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) {
    return iso
  }
  return date.toLocaleString()
}

function getFocusableElements(container) {
  if (!container) {
    return []
  }
  return Array.from(
    container.querySelectorAll(
      'button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
    ),
  )
}

export function HistoryDrawer({
  isOpen,
  onClose,
  returnFocusRef,
  inline = false,
  items,
  total,
  loading,
  error,
  storeCode,
  settingsSaving,
  onSearchChange,
  onLoadMore,
  onOpenReview,
  onDeleteReview,
  onDeleteAllReviews,
  onToggleStoreCode,
  onLoadReviewDetail,
}) {
  const drawerRef = useRef(null)
  const closeBtnRef = useRef(null)

  const [query, setQuery] = useState('')
  const [degradedOnly, setDegradedOnly] = useState(false)
  const [languageFilter, setLanguageFilter] = useState('')
  const [confirmDeleteId, setConfirmDeleteId] = useState(null)
  const [confirmDeleteAll, setConfirmDeleteAll] = useState(false)
  const [selectedIds, setSelectedIds] = useState([])
  const [compareState, setCompareState] = useState(null)
  const [compareLoading, setCompareLoading] = useState(false)
  const [compareError, setCompareError] = useState('')

  useEffect(() => {
    if (!isOpen || inline) {
      return undefined
    }
    closeBtnRef.current?.focus()
    const triggerEl = returnFocusRef?.current

    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
        return
      }
      if (event.key === 'Tab') {
        const focusables = getFocusableElements(drawerRef.current)
        if (focusables.length === 0) {
          return
        }
        const first = focusables[0]
        const last = focusables[focusables.length - 1]
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault()
          last.focus()
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault()
          first.focus()
        }
      }
    }

    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('keydown', handleKeyDown)
      triggerEl?.focus?.()
    }
  }, [inline, isOpen, onClose, returnFocusRef])

  if (!isOpen && !inline) {
    return null
  }

  function triggerFilterFetch(nextQuery, nextDegraded, nextLang) {
    onSearchChange({
      q: nextQuery,
      degraded: nextDegraded,
      language: nextLang,
    })
  }

  function toggleCompareSelection(id) {
    setCompareState(null)
    setCompareError('')
    setSelectedIds((prev) => {
      if (prev.includes(id)) {
        return prev.filter((item) => item !== id)
      }
      if (prev.length >= 2) {
        return [prev[1], id]
      }
      return [...prev, id]
    })
  }

  async function handleCompare() {
    if (selectedIds.length !== 2) {
      return
    }
    setCompareLoading(true)
    setCompareError('')
    try {
      const [first, second] = await Promise.all([
        onLoadReviewDetail(selectedIds[0]),
        onLoadReviewDetail(selectedIds[1]),
      ])
      const firstTime = Date.parse(first.created_at || '') || 0
      const secondTime = Date.parse(second.created_at || '') || 0
      const older = firstTime <= secondTime ? first : second
      const newer = firstTime <= secondTime ? second : first
      const diff = compareReviews(
        older.result?.findings || [],
        newer.result?.findings || [],
      )
      setCompareState({ older, newer, diff })
    } catch {
      setCompareError('Could not load both reviews to compare.')
    } finally {
      setCompareLoading(false)
    }
  }

  const content = (
    <>
        <div className="history-drawer-header">
          <div>
            <h2 className="history-drawer-title">Review history</h2>
            <p className="history-drawer-subtitle">
              {total} saved review{total === 1 ? '' : 's'}
            </p>
          </div>
          {!inline && (
            <button
              ref={closeBtnRef}
              type="button"
              className="btn-secondary btn-compact"
              aria-label="Close history"
              onClick={onClose}
            >
              Close
            </button>
          )}
        </div>

        <div className="history-privacy-box">
          <label className="history-checkbox-label">
            <input
              type="checkbox"
              checked={!storeCode}
              disabled={settingsSaving}
              onChange={(e) => onToggleStoreCode(!e.target.checked)}
            />
            <span>Don&apos;t store my code</span>
          </label>
          <p className="history-privacy-note">
            History lives in a local SQLite file on the server and never includes
            API keys.
          </p>
          <div className="history-privacy-actions">
            {confirmDeleteAll ? (
              <div className="history-confirm-row">
                <span className="history-confirm-text">Delete all saved reviews?</span>
                <button
                  type="button"
                  className="btn-danger btn-compact"
                  onClick={async () => {
                    const ok = await onDeleteAllReviews()
                    if (ok) {
                      setConfirmDeleteAll(false)
                      setSelectedIds([])
                      setCompareState(null)
                    }
                  }}
                >
                  Confirm delete all
                </button>
                <button
                  type="button"
                  className="btn-secondary btn-compact"
                  onClick={() => setConfirmDeleteAll(false)}
                >
                  Cancel
                </button>
              </div>
            ) : (
              <button
                type="button"
                className="btn-secondary btn-compact"
                disabled={total === 0}
                onClick={() => setConfirmDeleteAll(true)}
              >
                Delete all history
              </button>
            )}
          </div>
        </div>

        <div className="history-filters">
          <input
            type="search"
            className="text-input"
            aria-label="Search saved reviews"
            placeholder="Filter by filename..."
            value={query}
            onChange={(e) => {
              const next = e.target.value
              setQuery(next)
              triggerFilterFetch(next, degradedOnly, languageFilter)
            }}
          />
          <div className="history-filter-row">
            <label className="history-checkbox-label">
              <input
                type="checkbox"
                checked={degradedOnly}
                onChange={(e) => {
                  const next = e.target.checked
                  setDegradedOnly(next)
                  triggerFilterFetch(query, next, languageFilter)
                }}
              />
              <span>Degraded only</span>
            </label>
            <select
              className="select-input history-lang-select"
              aria-label="Filter history by language"
              value={languageFilter}
              onChange={(e) => {
                const next = e.target.value
                setLanguageFilter(next)
                triggerFilterFetch(query, degradedOnly, next)
              }}
            >
              <option value="">All languages</option>
              <option value="python">Python</option>
              <option value="javascript">JavaScript</option>
              <option value="typescript">TypeScript</option>
              <option value="other">Other</option>
            </select>
          </div>
        </div>

        {selectedIds.length > 0 && (
          <div className="history-compare-bar">
            <span>{selectedIds.length}/2 selected to compare</span>
            <div className="history-compare-actions">
              <button
                type="button"
                className="btn-primary btn-compact"
                disabled={selectedIds.length !== 2 || compareLoading}
                onClick={handleCompare}
              >
                {compareLoading ? 'Comparing...' : 'Compare'}
              </button>
              <button
                type="button"
                className="btn-secondary btn-compact"
                onClick={() => {
                  setSelectedIds([])
                  setCompareState(null)
                }}
              >
                Clear
              </button>
            </div>
          </div>
        )}

        {compareError && (
          <p className="inline-error" role="alert">
            {compareError}
          </p>
        )}

        {compareState && (
          <section className="history-compare-panel" aria-label="Review comparison">
            <div className="history-compare-header">
              <strong>
                Comparing {compareState.older.filename} &rarr;{' '}
                {compareState.newer.filename}
              </strong>
              <button
                type="button"
                className="btn-secondary btn-compact"
                onClick={() => setCompareState(null)}
              >
                Close comparison
              </button>
            </div>
            <div className="compare-groups">
              <div className="compare-group">
                <h3 className="compare-group-title compare-added">
                  Added ({compareState.diff.added.length})
                </h3>
                {compareState.diff.added.length === 0 ? (
                  <p className="compare-empty">None</p>
                ) : (
                  <ul className="compare-list">
                    {compareState.diff.added.map((f, i) => (
                      <li key={`add-${i}`}>
                        [{f.severity}] {f.title}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="compare-group">
                <h3 className="compare-group-title compare-resolved">
                  Resolved ({compareState.diff.resolved.length})
                </h3>
                {compareState.diff.resolved.length === 0 ? (
                  <p className="compare-empty">None</p>
                ) : (
                  <ul className="compare-list">
                    {compareState.diff.resolved.map((f, i) => (
                      <li key={`res-${i}`}>
                        [{f.severity}] {f.title}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="compare-group">
                <h3 className="compare-group-title">
                  Unchanged ({compareState.diff.unchanged.length})
                </h3>
                {compareState.diff.unchanged.length === 0 ? (
                  <p className="compare-empty">None</p>
                ) : (
                  <ul className="compare-list">
                    {compareState.diff.unchanged.map((pair, i) => (
                      <li key={`unc-${i}`}>
                        [{pair.newer.severity}] {pair.newer.title}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </section>
        )}

        {error && (
          <div className="banner banner-error" role="alert">
            {error}
          </div>
        )}

        <div className="history-list-wrap">
          {loading && items.length === 0 ? (
            <div className="empty-state">
              <p className="empty-title">Loading history...</p>
            </div>
          ) : items.length === 0 ? (
            <div className="empty-state">
              <p className="empty-title">No saved reviews yet</p>
              <p className="empty-subtitle">
                Completed reviews are saved automatically for replay and
                comparison.
              </p>
            </div>
          ) : (
            <ul className="history-list">
              {items.map((item) => {
                const sevCounts = item.counts_by_severity || {}
                const isChecked = selectedIds.includes(item.id)
                return (
                  <li key={item.id} className="history-item">
                    <div className="history-item-top">
                      <label className="history-item-select">
                        <input
                          type="checkbox"
                          aria-label={`Select ${item.filename} for comparison`}
                          checked={isChecked}
                          onChange={() => toggleCompareSelection(item.id)}
                        />
                        <span className="history-item-filename">
                          {item.filename}
                        </span>
                      </label>
                      {item.degraded && (
                        <span className="tag tag-unverified">degraded</span>
                      )}
                    </div>

                    <div className="history-item-meta">
                      <span>{formatTimestamp(item.created_at)}</span>
                      <span>
                        {item.finding_count} finding
                        {item.finding_count === 1 ? '' : 's'}
                      </span>
                      <span>{item.language}</span>
                    </div>

                    <div className="history-item-sevs">
                      {(sevCounts.critical || 0) > 0 && (
                        <span className="tag">crit: {sevCounts.critical}</span>
                      )}
                      {(sevCounts.high || 0) > 0 && (
                        <span className="tag">high: {sevCounts.high}</span>
                      )}
                      {(sevCounts.medium || 0) > 0 && (
                        <span className="tag">med: {sevCounts.medium}</span>
                      )}
                      {(sevCounts.low || 0) > 0 && (
                        <span className="tag">low: {sevCounts.low}</span>
                      )}
                    </div>

                    <div className="history-item-actions">
                      <button
                        type="button"
                        className="btn-secondary btn-compact"
                        onClick={() => onOpenReview(item.id)}
                      >
                        Open
                      </button>

                      {confirmDeleteId === item.id ? (
                        <div className="history-confirm-row">
                          <button
                            type="button"
                            className="btn-danger btn-compact"
                            onClick={async () => {
                              const ok = await onDeleteReview(item.id)
                              if (ok) {
                                setConfirmDeleteId(null)
                                setSelectedIds((prev) =>
                                  prev.filter((x) => x !== item.id),
                                )
                              }
                            }}
                          >
                            Confirm delete
                          </button>
                          <button
                            type="button"
                            className="btn-secondary btn-compact"
                            onClick={() => setConfirmDeleteId(null)}
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          className="btn-secondary btn-compact"
                          onClick={() => setConfirmDeleteId(item.id)}
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  </li>
                )
              })}
            </ul>
          )}

          {items.length < total && (
            <div className="history-load-more">
              <button
                type="button"
                className="btn-secondary btn-compact"
                disabled={loading}
                onClick={() =>
                  onLoadMore({
                    q: query,
                    degraded: degradedOnly,
                    language: languageFilter,
                    offset: items.length,
                  })
                }
              >
                {loading ? 'Loading...' : 'Load more'}
              </button>
            </div>
          )}
        </div>
    </>
  )

  if (inline) {
    return (
      <section className="panel history-inline-panel" aria-label="Review history">
        {content}
      </section>
    )
  }

  return (
    <div
      className="history-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose()
        }
      }}
    >
      <aside
        ref={drawerRef}
        className="history-drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Review history"
      >
        {content}
      </aside>
    </div>
  )
}
