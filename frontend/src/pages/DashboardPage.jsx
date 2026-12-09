import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useReviewContext } from '../context/useReviewContext'
import { formatElapsed } from '../lib/reviewHelpers'

const SEVERITY_ORDER = ['critical', 'high', 'medium', 'low', 'info']

async function readJsonResponse(response, label) {
  const contentType = response.headers?.get?.('content-type') || ''
  if (!response.ok) {
    throw new Error(`${label} request failed (HTTP ${response.status}).`)
  }
  if (contentType && !contentType.includes('application/json')) {
    throw new Error(
      `${label} returned an unexpected response. Check that the backend is running and the API proxy is configured.`,
    )
  }
  try {
    return await response.json()
  } catch {
    throw new Error(`${label} returned invalid JSON. Please retry in a moment.`)
  }
}

function getRunStatusBadge(item) {
  if (item.status === 'failed' || item.status === 'error') {
    return { className: 'badge-red', label: 'failed' }
  }
  if (item.degraded) {
    return { className: 'badge-amber', label: 'degraded' }
  }
  return { className: 'badge-green', label: 'complete' }
}

export function DashboardPage() {
  const { apiBaseUrl, backendStatus, hasActiveRun, anyRunning, handleStartNewReview } =
    useReviewContext()

  const [stats, setStats] = useState(null)
  const [recentItems, setRecentItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const fetchDashboardData = useCallback(async () => {
    const [statsRes, reviewsRes] = await Promise.all([
      fetch(`${apiBaseUrl}/stats/summary`),
      fetch(`${apiBaseUrl}/reviews?limit=5`),
    ])
    const [statsData, reviewsData] = await Promise.all([
      readJsonResponse(statsRes, 'Stats'),
      readJsonResponse(reviewsRes, 'Reviews'),
    ])
    return {
      statsData,
      items: Array.isArray(reviewsData?.items) ? reviewsData.items : [],
    }
  }, [apiBaseUrl])

  const loadDashboard = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const data = await fetchDashboardData()
      setStats(data.statsData)
      setRecentItems(data.items)
    } catch (err) {
      setError(err?.message || 'Failed to load dashboard data.')
    } finally {
      setLoading(false)
    }
  }, [fetchDashboardData])

  useEffect(() => {
    let active = true
    fetchDashboardData()
      .then((data) => {
        if (active) {
          setStats(data.statsData)
          setRecentItems(data.items)
          setError('')
        }
      })
      .catch((err) => {
        if (active) {
          setError(err?.message || 'Failed to load dashboard data.')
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
  }, [fetchDashboardData])

  const severityCounts = stats?.findings_by_severity || {}
  const totalFindings = SEVERITY_ORDER.reduce(
    (sum, sev) => sum + (Number(severityCounts[sev]) || 0),
    0,
  )
  const maxSeverityCount = Math.max(
    1,
    ...SEVERITY_ORDER.map((sev) => Number(severityCounts[sev]) || 0),
  )
  const totalRuns = Number(stats?.total_runs) || 0
  const isEmpty = !loading && !error && totalRuns === 0 && recentItems.length === 0

  return (
    <section className="panel dashboard-page" aria-label="Dashboard">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Dashboard</h2>
          <p className="empty-subtitle">
            Review activity summary, severity distribution, and recent runs.
          </p>
        </div>
        <div className="header-actions">
          <Link to="/new" className="btn-primary" onClick={handleStartNewReview}>
            New review
          </Link>
          {hasActiveRun && (
            <Link to="/new" className="btn-secondary">
              {anyRunning ? 'View running review' : 'View latest review'}
            </Link>
          )}
        </div>
      </div>

      {backendStatus === 'disconnected' && (
        <div className="banner banner-danger" role="alert">
          Backend is offline. Start the API server to load live stats and
          reviews.
        </div>
      )}

      {loading && (
        <div className="empty-state" role="status">
          <p className="empty-subtitle">Loading dashboard metrics...</p>
        </div>
      )}

      {!loading && error && (
        <div className="banner banner-danger" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="btn-secondary btn-compact"
            onClick={() => void loadDashboard()}
          >
            Retry
          </button>
        </div>
      )}

      {isEmpty && (
        <div className="empty-state">
          <p className="empty-title">No reviews recorded yet</p>
          <p className="empty-subtitle">
            Run your first single-file, diff, zip, or GitHub code review to
            populate metrics.
          </p>
          <Link to="/new" className="btn-primary" onClick={handleStartNewReview}>
            New review
          </Link>
        </div>
      )}

      {!loading && !error && !isEmpty && (
        <>
          <div className="dashboard-grid">
            <div className="dashboard-stat-card">
              <span className="field-label">Total reviews</span>
              <strong>{totalRuns}</strong>
            </div>
            <div className="dashboard-stat-card">
              <span className="field-label">Total findings</span>
              <strong>{totalFindings}</strong>
            </div>
            <div className="dashboard-stat-card">
              <span className="field-label">Avg duration</span>
              <strong>{formatElapsed(stats?.avg_duration_ms || 0)}</strong>
            </div>
          </div>

          <div className="dashboard-severity-section">
            <h3 className="panel-title">Severity distribution</h3>
            <div className="severity-bars" aria-label="Severity distribution">
              {SEVERITY_ORDER.map((sev) => {
                const count = Number(severityCounts[sev]) || 0
                const pct = Math.round((count / maxSeverityCount) * 100)
                return (
                  <div key={sev} className="severity-bar-row">
                    <span className="severity-bar-label">{sev}</span>
                    <div className="severity-bar-track">
                      <div
                        className={`severity-bar-fill severity-${sev}`}
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                    <span className="severity-bar-count">{count}</span>
                  </div>
                )
              })}
            </div>
          </div>

          <div className="dashboard-recent">
            <div className="panel-header">
              <h3 className="panel-title">Recent runs</h3>
              <Link to="/reviews" className="btn-secondary btn-compact">
                View all history
              </Link>
            </div>
            {recentItems.length === 0 ? (
              <p className="empty-subtitle">No saved reviews available.</p>
            ) : (
              <ul className="dashboard-recent-list">
                {recentItems.map((item) => {
                  const statusBadge = getRunStatusBadge(item)
                  return (
                    <li key={item.id} className="dashboard-recent-item">
                      <div className="dashboard-recent-meta">
                        <strong>{item.filename}</strong>
                        <span className="badge badge-neutral">
                          {item.language}
                        </span>
                        <span className={`badge ${statusBadge.className}`}>
                          {statusBadge.label}
                        </span>
                        <span className="empty-subtitle">
                          {item.finding_count} finding
                          {item.finding_count === 1 ? '' : 's'} ·{' '}
                          {formatElapsed(item.duration_ms || 0)}
                        </span>
                      </div>
                      <Link
                        to={`/reviews/${item.id}`}
                        className="btn-secondary btn-compact"
                      >
                        Open
                      </Link>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        </>
      )}
    </section>
  )
}
