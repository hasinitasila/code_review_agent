import { useEffect, useState } from 'react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import { useReviewContext } from '../context/useReviewContext'
import { Header } from './Header'
import { AVAILABLE_FIXTURES } from '../fixtures'
import './AppShell.css'

export function AppShell({ children }) {
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [paletteQuery, setPaletteQuery] = useState('')
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try {
      return window.localStorage.getItem('codereview_sidebar_collapsed') === 'true'
    } catch {
      return false
    }
  })
  useEffect(() => {
    try {
      document.documentElement.dataset.density =
        window.localStorage.getItem('codereview_density') || 'comfortable'
    } catch {
      document.documentElement.dataset.density = 'comfortable'
    }
  }, [])
  useEffect(() => {
    function handlePaletteShortcut(event) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setPaletteOpen((open) => !open)
        setPaletteQuery('')
      } else if (event.key === 'Escape') setPaletteOpen(false)
    }
    window.addEventListener('keydown', handlePaletteShortcut)
    return () => window.removeEventListener('keydown', handlePaletteShortcut)
  }, [])
  const {
    backendStatus,
    llmMode,
    modelName,
    theme,
    toggleTheme,
    maxCodeChars, batchLimits, batchEstimate, sourceMode, isRunning, isBatchRunning,
    selectedFixtureId, setSelectedFixtureId, replaySpeed, setReplaySpeed, startReplay,
    reviewState, anyRunning, handleStartNewReview,
    filename, savedViewInfo,
  } = useReviewContext()

  return (
    <div className={`shell-layout ${sidebarCollapsed ? 'sidebar-is-collapsed' : ''}`}>
      <aside className="shell-sidebar" aria-label="Sidebar">
        <div className="sidebar-brand">
          <div className="brand-mark" aria-hidden="true">
            CR
          </div>
          <span className="sidebar-brand-name">CodeReview</span>
          <button type="button" className="sidebar-collapse-btn" aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'} onClick={() => setSidebarCollapsed((current) => { const next = !current; try { window.localStorage.setItem('codereview_sidebar_collapsed', String(next)) } catch { /* Ignore storage errors. */ } return next })}>{sidebarCollapsed ? '›' : '‹'}<span className="visually-hidden">{sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}</span></button>
        </div>

        <nav className="sidebar-nav" aria-label="Primary navigation">
          <NavLink
            to="/"
            end
            aria-label="Dashboard"
            title="Dashboard"
            className={({ isActive }) =>
              `sidebar-link ${isActive ? 'active' : ''}`
            }
          >
            <svg className="sidebar-link-icon" aria-hidden="true" viewBox="0 0 24 24"><rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="5" rx="2"/><rect x="13" y="10" width="8" height="11" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/></svg><span className="sidebar-link-label">Dashboard</span>
          </NavLink>
          <NavLink
            to="/new"
            aria-label="New review"
            title="New review"
            className={({ isActive }) =>
              `sidebar-link ${isActive ? 'active' : ''}`
            }
            onClick={() => {
              if (pathname !== '/new' || reviewState.status !== 'idle' || sourceMode !== 'single') {
                handleStartNewReview()
              }
            }}
          >
            <svg className="sidebar-link-icon" aria-hidden="true" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg><span className="sidebar-link-label">New review</span>{anyRunning && <span className="sidebar-running-dot" aria-label="Review running" />}
          </NavLink>
          <NavLink
            to="/reviews"
            aria-label="History"
            title="History"
            className={({ isActive }) =>
              `sidebar-link ${isActive ? 'active' : ''}`
            }
          >
            <svg className="sidebar-link-icon" aria-hidden="true" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg><span className="sidebar-link-label">History</span>
          </NavLink>
          <NavLink
            to="/settings"
            aria-label="Settings"
            title="Settings"
            className={({ isActive }) =>
              `sidebar-link ${isActive ? 'active' : ''}`
            }
          >
            <svg className="sidebar-link-icon" aria-hidden="true" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1 1.2 2.1-2 2-2.2-1.2-.2.1-2.4 1v2.4h-3v-2.4l-2.4-1-.2-.1-2.2 1.2-2-2 1.2-2.1.1-.2-1-2.4H2v-3h2.4l1-2.4-.1-.2-1.2-2.1 2-2 2.2 1.2.2-.1 2.4-1V2h3v2.4l2.4 1 .2.1 2.2-1.2 2 2-1.2 2.1-.1.2 1 2.4H22v3h-2.4z" transform="translate(1 0) scale(.92)"/></svg><span className="sidebar-link-label">Settings</span>
          </NavLink>
          <NavLink
            to="/help"
            aria-label="Help"
            title="Help"
            className={({ isActive }) =>
              `sidebar-link ${isActive ? 'active' : ''}`
            }
          >
            <svg className="sidebar-link-icon" aria-hidden="true" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.6 2.6 0 1 1 4.9 1.2c-.8 1.2-2.4 1.3-2.4 3M12 17h.01"/></svg><span className="sidebar-link-label">Help</span>
          </NavLink>
        </nav>
        <footer className="sidebar-footer"><p title="Submitted code is analyzed as untrusted data and never executed.">Submitted code is analyzed as untrusted data and never executed.</p></footer>
      </aside>

      <div className="shell-body">
        <div className="app-shell">
          <Header
            backendStatus={backendStatus}
            llmMode={llmMode}
            modelName={modelName}
            maxCodeChars={maxCodeChars}
            batchLimits={batchLimits}
            batchEstimate={batchEstimate}
            sourceMode={sourceMode}
            isRunning={isRunning}
            isBatchRunning={isBatchRunning}
            selectedFixtureId={selectedFixtureId}
            setSelectedFixtureId={setSelectedFixtureId}
            replaySpeed={replaySpeed}
            setReplaySpeed={setReplaySpeed}
            startReplay={startReplay}
            fixtures={AVAILABLE_FIXTURES}
            reviewState={reviewState}
            reviewRunning={anyRunning}
            savedReviewFilename={pathname.startsWith('/reviews/') ? filename : ''}
            savedReviewDate={savedViewInfo?.createdAt}
            onStartNewReview={handleStartNewReview}
            theme={theme}
            onToggleTheme={toggleTheme}
          />

          <div className="shell-content">{children}</div>
          <footer className="app-footer" aria-hidden="true">
            Safety: Submitted code is analyzed statically as untrusted data and is never executed.
          </footer>

        </div>
      </div>
      {paletteOpen && <div className="command-palette-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setPaletteOpen(false) }}><section className="command-palette" role="dialog" aria-modal="true" aria-label="Command palette"><label htmlFor="command-palette-search">Go to a page or action</label><input id="command-palette-search" autoFocus value={paletteQuery} onChange={(event) => setPaletteQuery(event.target.value)} placeholder="Search commands…" /><div role="listbox" aria-label="Commands">{[
        { label: 'Dashboard', detail: 'Open review overview', run: () => navigate('/') },
        { label: 'New review', detail: 'Start with a blank review', run: () => { handleStartNewReview(); navigate('/new') } },
        { label: 'Review history', detail: 'Browse saved reviews', run: () => navigate('/reviews') },
        { label: 'Settings', detail: 'Preferences and layout', run: () => navigate('/settings') },
        { label: 'Help', detail: 'Learn how reviews work', run: () => navigate('/help') },
        { label: 'Toggle theme', detail: 'Switch light or dark appearance', run: toggleTheme },
      ].filter((item) => `${item.label} ${item.detail}`.toLowerCase().includes(paletteQuery.toLowerCase())).map((item) => <button type="button" role="option" key={item.label} onClick={() => { item.run(); setPaletteOpen(false) }}><strong>{item.label}</strong><span>{item.detail}</span></button>)}</div><small>Esc to close · ⌘K / Ctrl K to toggle</small></section></div>}
    </div>
  )
}
