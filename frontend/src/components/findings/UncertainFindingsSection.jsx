import { formatLineRange } from '../../lib/findingsOrganizer'
import { splitSourceTags } from '../../lib/reviewReducer'
import { SEVERITY_META } from './severityMeta'

export function UncertainFindingsSection({
  uncertainFindings = [],
  filename,
  onJumpToLines,
}) {
  if (!Array.isArray(uncertainFindings) || uncertainFindings.length === 0) {
    return null
  }

  return (
    <details className="uncertain-section">
      <summary className="uncertain-summary">
        <span>Uncertain observations</span>
        <span className="tag tag-unverified">Unverified</span>
        <span className="tab-count">{uncertainFindings.length}</span>
      </summary>
      <p className="empty-subtitle uncertain-note">
        These observations had low confidence or unverified evidence and are
        excluded from the main risk score and patch export.
      </p>
      <div className="uncertain-list">
        {uncertainFindings.map((item, idx) => {
          const sev = SEVERITY_META[item.severity] || SEVERITY_META.info
          const sources = splitSourceTags(item.source)
          return (
            <div
              key={item.id || `uncertain-${idx}`}
              className="uncertain-card"
            >
              <div className="finding-row-top">
                <div className="finding-pills">
                  <span className={`severity-pill ${sev.className}`}>
                    {sev.label}
                  </span>
                  <span className="tag tag-category">{item.category}</span>
                  {sources.map((src) => (
                    <span
                      key={src}
                      className={`tag tag-source tag-source-${src}`}
                    >
                      {src}
                    </span>
                  ))}
                  <span className="tag tag-unverified">unverified</span>
                </div>
                <button
                  type="button"
                  className="line-jump-btn"
                  onClick={() =>
                    onJumpToLines?.(item.line_start, item.line_end)
                  }
                >
                  {formatLineRange(item.line_start, item.line_end)}
                </button>
              </div>
              <strong className="uncertain-title">
                {item.title} ({item.file || filename})
              </strong>
              <p className="finding-description">{item.description}</p>
            </div>
          )
        })}
      </div>
    </details>
  )
}
