import { HowItWorks } from '../components/HowItWorks'
import { useReviewContext } from '../context/useReviewContext'

export function HelpPage() {
  const { backendStatus } = useReviewContext()

  return (
    <div className="help-page">
      {backendStatus === 'disconnected' && (
        <div className="banner banner-neutral" role="status">
          Backend is currently offline. You can still review the pipeline
          guide or run offline demo replays from New review.
        </div>
      )}
      <HowItWorks open />
    </div>
  )
}
