import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { HistoryDrawer } from '../components/HistoryDrawer'
import { useReviewContext } from '../context/useReviewContext'

export function HistoryPage() {
  const navigate = useNavigate()
  const { backendStatus, history } = useReviewContext()
  const {
    items,
    total,
    loading,
    error,
    storeCode,
    settingsSaving,
    fetchReviews,
    fetchSettings,
    updateStoreCode,
    loadReviewDetail,
    deleteReview,
    deleteAllReviews,
  } = history

  useEffect(() => {
    fetchReviews({ offset: 0 })
    fetchSettings()
  }, [fetchReviews, fetchSettings])

  return (
    <>
      {backendStatus === 'disconnected' && (
        <div className="banner banner-danger" role="alert">
          Backend is offline. Saved history cannot be fetched until the server
          is running.
        </div>
      )}

      <HistoryDrawer
        inline
        isOpen
        onClose={() => navigate('/new')}
        items={items}
        total={total}
        loading={loading}
        error={error}
        storeCode={storeCode}
        settingsSaving={settingsSaving}
        onSearchChange={(filters) => fetchReviews({ ...filters, offset: 0 })}
        onLoadMore={(filters) => fetchReviews({ ...filters, append: true })}
        onOpenReview={(reviewId) => navigate(`/reviews/${reviewId}`)}
        onDeleteReview={deleteReview}
        onDeleteAllReviews={deleteAllReviews}
        onToggleStoreCode={updateStoreCode}
        onLoadReviewDetail={loadReviewDetail}
      />
    </>
  )
}
