export function Header({ backendStatus, llmMode, modelName }) {
  const backendBadge = {
    checking: { className: 'badge-neutral', label: 'Checking backend...' },
    connected: { className: 'badge-green', label: 'Backend connected' },
    disconnected: { className: 'badge-red', label: 'Backend disconnected' },
  }[backendStatus]

  const modeBadge =
    llmMode === 'mock'
      ? { className: 'badge-amber', label: 'Mock mode' }
      : llmMode === 'live'
        ? { className: 'badge-green', label: 'Gemini live' }
        : null

  return (
    <header className="app-header">
      <div className="header-brand">
        <div className="brand-mark" aria-hidden="true">
          CR
        </div>
        <div>
          <h1 className="brand-title">CodeReview Agent</h1>
          <p className="brand-subtitle">
            Multi-agent code review with static tools and live reasoning trace
          </p>
        </div>
      </div>

      <div className="header-badges" aria-label="System status">
        <span className={`badge ${backendBadge.className}`}>
          <span className="badge-dot" aria-hidden="true" />
          {backendBadge.label}
        </span>
        {modeBadge && (
          <span
            className={`badge ${modeBadge.className}`}
            title={modelName ? `Model: ${modelName}` : undefined}
          >
            <span className="badge-dot" aria-hidden="true" />
            {modeBadge.label}
          </span>
        )}
      </div>
    </header>
  )
}
