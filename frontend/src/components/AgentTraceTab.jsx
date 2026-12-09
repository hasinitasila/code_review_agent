import { useEffect, useRef, useState } from 'react'
import { AGENT_GROUPS } from '../lib/reviewReducer'
import './AgentTraceTab.css'

const EVENT_BADGE_MAP = {
  started: { icon: '▶', label: 'start', className: 'evt-neutral' },
  tool_call: { icon: '⚙', label: 'tool', className: 'evt-tool' },
  tool_result: { icon: '✓', label: 'result', className: 'evt-tool' },
  thinking: { icon: '…', label: 'thinking', className: 'evt-thinking' },
  plan: { icon: '☰', label: 'plan', className: 'evt-plan' },
  agent_start: { icon: '●', label: 'agent', className: 'evt-neutral' },
  finding: { icon: '!', label: 'finding', className: 'evt-finding' },
  verify: { icon: '✔', label: 'verify', className: 'evt-verify' },
  agent_done: { icon: '✓', label: 'done', className: 'evt-neutral' },
  warning: { icon: '▲', label: 'warning', className: 'evt-warning' },
  done: { icon: '★', label: 'complete', className: 'evt-verify' },
  error: { icon: '✕', label: 'error', className: 'evt-error' },
}

const STATUS_DISPLAY = {
  waiting: { label: 'Waiting', className: 'agent-status-waiting' },
  running: { label: 'Running', className: 'agent-status-running' },
  done: { label: 'Done', className: 'agent-status-done' },
  failed: { label: 'Failed', className: 'agent-status-failed' },
  skipped: { label: 'Skipped (not in plan)', className: 'agent-status-skipped' },
}

function formatDuration(ms) {
  if (typeof ms !== 'number') {
    return null
  }
  if (ms < 1000) {
    return `${ms} ms`
  }
  return `${(ms / 1000).toFixed(2)} s`
}

export function AgentTraceTab({
  state,
  idleSeconds = 0,
  canRetry = false,
  onStopClick,
  onRetryClick,
}) {
  const [warningsExpanded, setWarningsExpanded] = useState(false)
  const [autoScroll, setAutoScroll] = useState(true)
  const scrollContainerRef = useRef(null)

  useEffect(() => {
    if (!autoScroll || !scrollContainerRef.current) {
      return
    }
    const el = scrollContainerRef.current
    el.scrollTop = el.scrollHeight
  }, [state.events.length, autoScroll])

  function handleScroll() {
    const el = scrollContainerRef.current
    if (!el) {
      return
    }
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight
    if (distanceFromBottom > 36) {
      if (autoScroll) {
        setAutoScroll(false)
      }
    } else if (!autoScroll) {
      setAutoScroll(true)
    }
  }

  function handleJumpToLatest() {
    setAutoScroll(true)
    if (scrollContainerRef.current) {
      scrollContainerRef.current.scrollTop =
        scrollContainerRef.current.scrollHeight
    }
  }

  if (state.status === 'idle') {
    return (
      <div className="empty-state">
        <p className="empty-title">No agent trace yet</p>
        <p className="empty-subtitle">
          Click <strong>Run review</strong> to watch the live multi-agent
          pipeline, or pick a recorded demo from{' '}
          <strong>Load demo result</strong>.
        </p>
      </div>
    )
  }

  const specialistKeys = ['bug', 'security', 'performance', 'style']
  const specialistsStarted = specialistKeys.some(
    (key) => state.agents[key]?.status !== 'waiting',
  )
  const specialistsDone =
    specialistsStarted &&
    specialistKeys.every((key) =>
      ['done', 'failed', 'skipped'].includes(state.agents[key]?.status),
    )
  const pipelineSteps = [
    { label: 'Prepare', done: state.events.some((event) => event.type === 'started') },
    { label: 'Static analysis', done: (state.analyzerStatuses || []).length > 0 || Boolean(state.plan) },
    { label: 'Planning', done: Boolean(state.plan) },
    { label: 'Specialists', done: specialistsDone },
    { label: 'Verifier', done: state.agents.verifier?.status === 'done' || state.verifyMeta != null },
    { label: 'Done', done: state.status === 'done' },
  ]
  const activeStep = pipelineSteps.findIndex((step) => !step.done)

  return (
    <div className="trace-container">
      <ol className="review-stepper" aria-label="Review pipeline progress">
        {pipelineSteps.map((step, index) => {
          const stepState = step.done ? 'done' : index === activeStep && state.status === 'running' ? 'active' : 'pending'
          return (
            <li key={step.label} className={`review-step review-step-${stepState}`} aria-current={stepState === 'active' ? 'step' : undefined}>
              <span className="review-step-marker" aria-hidden="true">{step.done ? '✓' : index + 1}</span>
              <span>{step.label}</span>
            </li>
          )
        })}
      </ol>
      {state.status === 'running' && (
        <p className="trace-idle-indicator" role="status">No new agent activity for {idleSeconds}s</p>
      )}
      {state.status === 'cancelled' && (
        <div className="banner banner-neutral" role="status">
          <strong>Review cancelled</strong> — partial trace and any findings
          received so far were kept.
        </div>
      )}

      {state.status === 'error' && state.errorMessage && (
        <div className="banner banner-error banner-error-row" role="alert">
          <div>
            <strong>Review error:</strong> {state.errorMessage}
          </div>
          {canRetry && onRetryClick && (
            <button
              type="button"
              className="banner-retry-btn"
              onClick={onRetryClick}
            >
              Retry
            </button>
          )}
        </div>
      )}

      {state.status === 'running' && idleSeconds >= 30 && (
        <div className="banner banner-warning banner-warning-header" role="status">
          <span>
            {idleSeconds >= 60
              ? 'Still waiting for the model (60s+) — you can stop if needed.'
              : 'Still waiting for the model...'}
          </span>
          {idleSeconds >= 60 && onStopClick && (
            <button
              type="button"
              className="banner-toggle"
              onClick={onStopClick}
            >
              Stop
            </button>
          )}
        </div>
      )}

      {state.warnings.length > 0 && (
        <div
          className="banner banner-warning"
          role="region"
          aria-label="Review warnings"
        >
          <div className="banner-warning-header">
            <span>
              <strong>
                {state.warnings.length} warning
                {state.warnings.length === 1 ? '' : 's'}
              </strong>{' '}
              during review
            </span>
            <button
              type="button"
              className="banner-toggle"
              aria-expanded={warningsExpanded}
              onClick={() => setWarningsExpanded((prev) => !prev)}
            >
              {warningsExpanded ? 'Hide details' : 'Show details'}
            </button>
          </div>
          {warningsExpanded && (
            <ul className="warning-list">
              {state.warnings.map((w, idx) => (
                <li key={w.id || idx}>
                  <span className="warning-agent">{w.agent}:</span> {w.message}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {(state.detectedLanguage || (state.analyzerStatuses || []).length > 0) && (
        <div className="trace-env-strip" aria-label="Language and analyzers">
          {state.detectedLanguage && (
            <span className="tag tag-accent">
              Language: {state.detectedLanguage}
            </span>
          )}
          {(state.analyzerStatuses || []).map((a) => (
            <span
              key={a.name}
              className={`tag ${a.status === 'ran' ? 'tag-live' : 'tag-unverified'}`}
              title={a.reason || undefined}
            >
              {a.name}: {a.status}
              {a.status === 'skipped' && a.reason ? ` (${a.reason})` : ''}
            </span>
          ))}
        </div>
      )}

      {state.plan && (
        <div className="plan-card" aria-label="Review plan">
          <div className="plan-card-header">
            <span className="plan-title">Execution Plan</span>
            <span className="plan-meta">
              {state.plan.specialists.length} specialist
              {state.plan.specialists.length === 1 ? '' : 's'} ·{' '}
              {state.plan.chunkIndices.length} chunk
              {state.plan.chunkIndices.length === 1 ? '' : 's'}
            </span>
          </div>
          {state.plan.reasoning && (
            <p className="plan-reasoning">{state.plan.reasoning}</p>
          )}
          <div className="plan-specialists">
            {state.plan.specialists.map((spec) => (
              <span key={spec} className="tag tag-accent">
                {spec}
              </span>
            ))}
          </div>
          {state.plan.reasons.length > 0 && (
            <ul className="plan-reasons">
              {state.plan.reasons.map((item) => (
                <li key={item.target}>
                  <strong className="reason-target">{item.target}:</strong>{' '}
                  <span>{item.reason}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      <div className="timeline-scroll-wrapper">
        {!autoScroll && (
          <button
            type="button"
            className="jump-latest-btn"
            onClick={handleJumpToLatest}
          >
            Jump to latest ↓
          </button>
        )}

        <div
          ref={scrollContainerRef}
          className="agent-timeline agent-timeline-scroll"
          role="list"
          aria-label="Agent timeline"
          onScroll={handleScroll}
        >
          {AGENT_GROUPS.map((group) => {
            const agent = state.agents[group.key]
            const statusMeta =
              STATUS_DISPLAY[agent.status] || STATUS_DISPLAY.waiting
            const formattedDuration = formatDuration(agent.durationMs)
            const showFindingCount =
              agent.findingCount > 0 ||
              ['bug', 'security', 'performance', 'style'].includes(group.key)

            return (
              <div key={group.key} className="agent-card" role="listitem">
                <div className="agent-card-header">
                  <div className="agent-title-row">
                    <span className="agent-name">{group.label}</span>
                    <span className={`agent-status-pill ${statusMeta.className}`}>
                      <span className="badge-dot" aria-hidden="true" />
                      {statusMeta.label}
                    </span>
                  </div>
                  <div className="agent-stats">
                    {showFindingCount && (
                      <span className="agent-stat">
                        {agent.findingCount} finding
                        {agent.findingCount === 1 ? '' : 's'}
                      </span>
                    )}
                    {formattedDuration && (
                      <span className="agent-stat">{formattedDuration}</span>
                    )}
                  </div>
                </div>

                {agent.events.length > 0 && (
                  <ul className="agent-events">
                    {agent.events.map((evt, idx) => {
                      const meta =
                        EVENT_BADGE_MAP[evt.type] || EVENT_BADGE_MAP.started
                      return (
                        <li
                          key={evt.id || `${group.key}-${idx}`}
                          className="agent-event-row"
                        >
                          <span
                            className={`evt-badge ${meta.className}`}
                            aria-label={meta.label}
                            title={evt.type}
                          >
                            <span aria-hidden="true">{meta.icon}</span>
                          </span>
                          <span className="evt-message">{evt.message}</span>
                        </li>
                      )
                    })}
                  </ul>
                )}
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}
