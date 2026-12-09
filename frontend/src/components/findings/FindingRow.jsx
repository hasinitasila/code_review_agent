import { formatLineRange } from '../../lib/findingsOrganizer'
import { splitSourceTags } from '../../lib/reviewReducer'
import { SEVERITY_META } from './severityMeta'

export function FindingRow({
  finding,
  filename,
  isSelected,
  isFocused,
  onSelect,
  onJumpToLines,
  rowRef,
}) {
  const sev = SEVERITY_META[finding.severity] || SEVERITY_META.info
  const tools = splitSourceTags(finding.source)
  const fileLabel = finding.file || filename || 'snippet'
  const lineLabel = finding.line_start
    ? `${fileLabel}:${finding.line_start}`
    : fileLabel

  return (
    <article
      ref={rowRef}
      tabIndex={isFocused ? 0 : -1}
      aria-selected={isSelected}
      data-finding-id={finding.id}
      className={`finding-row ${isSelected ? 'finding-card-selected' : ''} ${
        finding.unverified ? 'finding-card-unverified' : ''
      }`}
      onClick={onSelect}
    >
      <div className="finding-row-severity"><span className={`severity-pill ${sev.className}`}><span aria-hidden="true">{sev.icon}</span>{sev.label}</span></div>
      <h3 className="finding-title">
        <button
          type="button"
          className="finding-title-btn"
          aria-expanded={isSelected}
          onClick={(e) => {
            e.stopPropagation()
            onSelect(e)
          }}
        >
          {finding.title}
        </button>
      </h3>
      <p className="finding-row-brief">{String(finding.description || finding.impact || finding.suggestion || 'Review this location for a potential issue.').replace(/\([^)]*https?:\/\/[^)]*\)/gi, ' ').replace(/https?:\/\/[^\s)]+/gi, ' ').replace(/\s+/g, ' ').trim().slice(0, 180)}</p>
      <div className="finding-row-meta"><span>{lineLabel}{finding.line_end && finding.line_end !== finding.line_start ? `–${finding.line_end}` : ''}</span><span>{finding.category || 'uncategorized'}</span><span className={finding.unverified ? 'unverified' : 'confirmed'}>{finding.unverified ? 'unverified' : 'Confirmed'}</span></div>
      <span className="visually-hidden">{tools.map((tool) => <span key={tool}>{tool}</span>)}</span>
      <button type="button" className="finding-row-jump" onClick={(event) => { event.stopPropagation(); onJumpToLines?.(finding.line_start, finding.line_end) }} aria-label={`Show ${formatLineRange(finding.line_start, finding.line_end)} in source`}>↗</button>
    </article>
  )
}
