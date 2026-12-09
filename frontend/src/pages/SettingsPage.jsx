import { useEffect, useState } from 'react'
import { useReviewContext } from '../context/useReviewContext'
import { DEFAULT_SPLIT_PERCENT } from '../hooks/useLayoutPreferences'

export function SettingsPage() {
  const {
    backendStatus,
    llmMode,
    modelName,
    keyConfigured,
    theme,
    toggleTheme,
    splitPercent,
    traceCollapsed,
    setSplitPercent,
    toggleTraceCollapsed,
    maxCodeChars,
    batchLimits,
    history,
  } = useReviewContext()

  const {
    storeCode,
    settingsSaving,
    error: historyError,
    fetchSettings,
    updateStoreCode,
  } = history

  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [density, setDensity] = useState(() => {
    try {
      return window.localStorage.getItem('codereview_density') || 'comfortable'
    } catch {
      return 'comfortable'
    }
  })

  useEffect(() => {
    document.documentElement.dataset.density = density
    try {
      window.localStorage.setItem('codereview_density', density)
    } catch {
      // Keep the current session setting even when storage is unavailable.
    }
  }, [density])

  useEffect(() => {
    let active = true
    fetchSettings()
      .then(() => {
        if (active) {
          setLoadError('')
        }
      })
      .catch((err) => {
        if (active) {
          setLoadError(err?.message || 'Could not load history settings.')
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false)
        }
      })
    return () => {
      active = false
    }
  }, [fetchSettings])

  const providerLabel =
    llmMode === 'mock' ? 'mock' : llmMode === 'live' ? 'gemini' : 'unknown'

  return (
    <section className="panel settings-page" aria-label="Settings">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Settings</h2>
          <p className="empty-subtitle">
            Read-only runtime configuration, privacy, appearance, and layout
            preferences.
          </p>
        </div>
      </div>

      {backendStatus === 'disconnected' && (
        <div className="banner banner-danger" role="alert">
          Backend is offline. Runtime config and privacy settings cannot be
          synced.
        </div>
      )}

      {(loadError || historyError) && (
        <div className="banner banner-danger" role="alert">
          {loadError || historyError}
        </div>
      )}

      <div className="settings-section">
        <h3>Runtime Configuration (Read-Only)</h3>
        <div className="dashboard-grid">
          <div className="dashboard-stat-card">
            <span className="field-label">Provider</span>
            <strong>{providerLabel}</strong>
          </div>
          <div className="dashboard-stat-card">
            <span className="field-label">Model</span>
            <strong>{modelName || '—'}</strong>
          </div>
          <div className="dashboard-stat-card">
            <span className="field-label">API Key Configured</span>
            <strong>{keyConfigured ? 'Configured' : 'Not configured'}</strong>
          </div>
        </div>
        <p className="history-privacy-note">
          Limits: max {maxCodeChars.toLocaleString()} chars · max{' '}
          {batchLimits?.maxFilesPerBatch ?? 10} batch files · max{' '}
          {Math.round((batchLimits?.maxZipBytes ?? 2_000_000) / 1_000_000)} MB
          zip · max {batchLimits?.maxLlmCallsPerBatch ?? 40} batch LLM calls.
        </p>
      </div>

      <div className="settings-section">
        <h3>History Privacy</h3>
        {loading ? (
          <p className="empty-subtitle" role="status">
            Loading privacy setting...
          </p>
        ) : (
          <>
            <label className="history-checkbox-label">
              <input
                type="checkbox"
                checked={!storeCode}
                disabled={settingsSaving || backendStatus === 'disconnected'}
                onChange={(e) => updateStoreCode(!e.target.checked)}
              />
              <span>Don&apos;t store my code</span>
            </label>
            <p className="history-privacy-note">
              When enabled, saved reviews omit raw source code in the local
              SQLite history database.
            </p>
          </>
        )}
      </div>

      <div className="settings-section">
        <h3>Appearance &amp; Layout</h3>
        <div className="header-actions">
          <div className="density-control" role="group" aria-label="Interface density">
            <button
              type="button"
              className={`btn-secondary btn-compact ${density === 'comfortable' ? 'active' : ''}`}
              aria-pressed={density === 'comfortable'}
              onClick={() => setDensity('comfortable')}
            >
              Comfortable
            </button>
            <button
              type="button"
              className={`btn-secondary btn-compact ${density === 'compact' ? 'active' : ''}`}
              aria-pressed={density === 'compact'}
              onClick={() => setDensity('compact')}
            >
              Compact
            </button>
          </div>
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={toggleTheme}
          >
            Theme: {theme === 'dark' ? 'Dark' : 'Light'} (toggle)
          </button>
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={toggleTraceCollapsed}
          >
            Default trace: {traceCollapsed ? 'Collapsed' : 'Expanded'}
          </button>
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={() => setSplitPercent(DEFAULT_SPLIT_PERCENT)}
          >
            Reset split ({splitPercent}%)
          </button>
        </div>
      </div>
    </section>
  )
}
