import { ReviewWorkspace } from '../components/ReviewWorkspace'
import { useReviewContext } from '../context/useReviewContext'

export function NewReviewPage() {
  const {
    backendStatus,
  } = useReviewContext()

  return (
    <div className="review-page">
      {backendStatus === 'disconnected' && (
        <div className="banner banner-danger" role="alert">
          Backend is offline. Connect the API server to run live or static
          reviews.
        </div>
      )}

      <ReviewWorkspace readOnly={false} />
    </div>
  )
}
