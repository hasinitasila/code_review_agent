import './Header.css'

function SunIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2" />
      <path d="M12 20v2" />
      <path d="m4.93 4.93 1.41 1.41" />
      <path d="m17.66 17.66 1.41 1.41" />
      <path d="M2 12h2" />
      <path d="M20 12h2" />
      <path d="m6.34 17.66-1.41 1.41" />
      <path d="m19.07 4.93-1.41 1.41" />
    </svg>
  )
}

function MoonIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
    </svg>
  )
}

function HelpIcon() {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="12" r="10" />
      <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" />
      <path d="M12 17h.01" />
    </svg>
  )
}

export function Header({
  backendStatus,
  llmMode,
  modelName,
  theme = 'light',
  onToggleTheme,
  helpOpen = false,
  onToggleHelp,
  onOpenHistory,
  historyButtonRef,
}) {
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

  const themeLabel =
    theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'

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

      <div className="header-right">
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

        <div className="header-actions">
          {onOpenHistory && (
            <button
              ref={historyButtonRef}
              type="button"
              className="btn-secondary btn-compact"
              onClick={onOpenHistory}
            >
              History
            </button>
          )}
          {onToggleTheme && (
            <button
              type="button"
              className="icon-btn"
              aria-label={themeLabel}
              title={themeLabel}
              onClick={onToggleTheme}
            >
              {theme === 'dark' ? <SunIcon /> : <MoonIcon />}
            </button>
          )}
          {onToggleHelp && (
            <button
              type="button"
              className="icon-btn"
              aria-label="Toggle pipeline help"
              aria-expanded={helpOpen}
              title="How the pipeline works"
              onClick={onToggleHelp}
            >
              <HelpIcon />
            </button>
          )}
        </div>
      </div>
    </header>
  )
}
