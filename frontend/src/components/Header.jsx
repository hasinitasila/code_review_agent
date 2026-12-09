import './Header.css'
import { useLocation, useNavigate } from 'react-router-dom'
import { Popover } from './ui/Popover'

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
  maxCodeChars = 0, batchLimits, batchEstimate, sourceMode = 'single', isRunning = false, isBatchRunning = false,
  selectedFixtureId = '', setSelectedFixtureId, replaySpeed = 1, setReplaySpeed, startReplay, fixtures = [],
  reviewState, reviewRunning = false, onStartNewReview,
  savedReviewFilename = '', savedReviewDate,
}) {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const basePageTitle = {
    '/': 'Dashboard',
    '/new': 'New review',
    '/reviews': 'Review history',
    '/settings': 'Settings',
    '/help': 'Help',
  }[pathname] || (pathname.startsWith('/reviews/') ? 'Saved review' : 'Code review')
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
  const isReviewPage = pathname === '/new'
  const stage = reviewRunning ? 'analyze' : reviewState?.status === 'done' || reviewState?.status === 'cancelled' || reviewState?.status === 'error' ? 'findings' : 'compose'

  return (
    <header className="app-header">
      <div className="header-brand">
        <div>
          <div className="brand-title" aria-label={basePageTitle}>{isReviewPage ? <><span>New review</span><span className="header-breadcrumb-separator">/</span><span>{stage === 'compose' ? 'Compose' : stage === 'analyze' ? 'Analyze' : 'Findings'}</span></> : pathname.startsWith('/reviews/') ? <><button type="button" className="header-breadcrumb-link" onClick={() => navigate('/reviews')}>History</button><span className="header-breadcrumb-separator">/</span><span className="header-breadcrumb-file" title={savedReviewFilename || 'Saved review'}>{savedReviewFilename || 'Saved review'}</span><span className="header-breadcrumb-separator">/</span><span className="header-breadcrumb-date">{savedReviewDate ? new Date(savedReviewDate).toLocaleString() : 'Read only'}</span></> : basePageTitle}</div>
          {isReviewPage && <nav className="header-stage-stepper" aria-label="Review stages">{[['compose','1 Compose'],['analyze','2 Analyze'],['findings','3 Findings']].map(([id,label],index) => { const unavailable = id === 'analyze' && !reviewRunning && stage === 'compose'; return <button key={id} type="button" className={`header-stage-item ${stage === id ? 'active' : ''} ${['compose','analyze','findings'].indexOf(stage) > index ? 'complete' : ''}`} aria-current={stage === id ? 'step' : undefined} disabled={unavailable} title={unavailable ? 'Start a review before opening analysis' : undefined} onClick={() => { if (id === 'compose') { if (stage !== 'compose') onStartNewReview?.(); navigate('/new') } else document.querySelector(id === 'analyze' ? '.analysis-stage' : '.findings-stage')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}>{label}</button> })}</nav>}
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
          {isReviewPage && <Popover label="Review configuration" triggerAriaLabel="Review configuration" trigger={<><span className="config-status-dot" /><span>{llmMode === 'mock' ? 'mock' : 'gemini'}</span><strong>{modelName || 'Model unavailable'}</strong><span aria-hidden="true">⌄</span></>} triggerClassName="review-config-trigger">
            <strong className="config-summary-title">Review limits</strong>
            <span className="badge badge-neutral">Provider: {llmMode === 'mock' ? 'mock' : 'gemini'}</span>
            <span className="badge badge-neutral">Up to {Number(maxCodeChars || 0).toLocaleString()} chars</span>
            <span className="badge badge-neutral">Batch limit {batchLimits?.maxFilesPerBatch ?? 10} files</span>
            {sourceMode !== 'single' && batchEstimate && <span className="badge badge-neutral">Estimate: {batchEstimate.total_estimated_llm_calls} calls · {batchEstimate.file_count} files</span>}
            {fixtures.length > 0 && <><strong>Demo replay</strong><select className="select-input" aria-label="Demo fixture" value={selectedFixtureId} disabled={isRunning || isBatchRunning} title={isRunning || isBatchRunning ? 'Stop the active review before selecting a demo' : undefined} onChange={(event) => setSelectedFixtureId?.(event.target.value)}>{fixtures.map((fixture) => <option key={fixture.id} value={fixture.id}>{fixture.label}</option>)}</select><select className="select-input" aria-label="Replay speed" value={replaySpeed} disabled={isRunning || isBatchRunning} title={isRunning || isBatchRunning ? 'Stop the active review before changing replay speed' : undefined} onChange={(event) => setReplaySpeed?.(Number(event.target.value))}><option value={1}>1x</option><option value={2}>2x</option></select><button type="button" className="btn-secondary btn-compact" disabled={isRunning || isBatchRunning} title={isRunning || isBatchRunning ? 'Stop the active review before loading a demo' : 'Load the selected demo review'} onClick={startReplay}>Load demo result</button></>}
          </Popover>}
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
