import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ReviewWorkspace } from '../components/ReviewWorkspace'
import { useReviewContext } from '../context/useReviewContext'

export function SavedReviewPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { savedViewInfo, handleOpenSavedReview, handleExitSavedView, handleStartNewReview } =
    useReviewContext()
  const [loadError, setLoadError] = useState(null)

  useEffect(() => {
    if (!id) {
      return
    }
    let active = true
    handleOpenSavedReview(id)
      .then(() => {
        if (active) {
          setLoadError(null)
        }
      })
      .catch((err) => {
        if (active) {
          setLoadError({ id, message: err?.message || 'Could not load saved review.' })
        }
      })
    return () => {
      active = false
    }
  }, [handleOpenSavedReview, id])

  if (loadError?.id === id) {
    return (
      <section className="panel empty-state" aria-label="Saved review error">
        <p className="empty-title">Could not load saved review</p>
        <p className="empty-subtitle">{loadError.message}</p>
        <Link to="/reviews" className="btn-secondary btn-compact">
          Back to history
        </Link>
      </section>
    )
  }

  return (
    <>
      {savedViewInfo && (
        <div className="banner banner-neutral saved-view-banner" role="status">
          <div className="saved-review-copy">
            <strong>Saved review · {new Date(savedViewInfo.createdAt).toLocaleString()} · Read only</strong>
            {!savedViewInfo.storedCode && <span className="saved-no-code-note">Source code was not stored for this review because privacy mode is enabled.</span>}
          </div>
          <div className="header-actions">
            <button
              type="button"
              className="btn-secondary btn-compact"
              onClick={() => navigate('/reviews')}
            >
              Back to history
            </button>
            <button
              type="button"
              className="btn-primary btn-compact"
              disabled={!savedViewInfo.storedCode}
              title={!savedViewInfo.storedCode ? 'Re-run is unavailable because source code was not stored' : 'Re-run this saved code'}
              aria-label={!savedViewInfo.storedCode ? 'Re-run unavailable: source code was not stored' : 'Re-run this code'}
              onClick={() => {
                handleExitSavedView()
                navigate('/new')
              }}
            >
              Re-run this code
            </button>
            <button type="button" className="btn-secondary btn-compact" onClick={() => { handleStartNewReview(); navigate('/new') }}>New review</button>
          </div>
        </div>
      )}

      <ReviewWorkspace readOnly />
    </>
  )
}
