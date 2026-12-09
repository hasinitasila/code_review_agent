import { useMemo } from 'react'
import { SEVERITY_ORDER } from '../../lib/riskScore'
import { SEVERITY_META } from './severityMeta'

export function SeverityDonut({ counts, total, score, level }) {
  const radius = 42
  const circumference = 2 * Math.PI * radius
  const segments = useMemo(() => {
    if (!total) {
      return []
    }
    let offset = 0
    const list = []
    for (const sev of SEVERITY_ORDER) {
      const count = counts[sev] || 0
      if (count <= 0) {
        continue
      }
      const fraction = count / total
      const dash = fraction * circumference
      list.push({
        sev,
        dash,
        offset,
        color: SEVERITY_META[sev].color,
      })
      offset += dash
    }
    return list
  }, [counts, total, circumference])

  return (
    <div
      className="dashboard-donut-wrap"
      aria-label={`Risk score ${score} out of 100`}
    >
      <svg
        className="dashboard-donut-svg"
        viewBox="0 0 110 110"
        width="96"
        height="96"
        role="img"
        aria-label={`Severity distribution donut: risk score ${score} of 100 (${level})`}
      >
        <circle
          cx="55"
          cy="55"
          r={radius}
          fill="none"
          stroke="var(--border-subtle)"
          strokeWidth="12"
        />
        {segments.map((seg) => (
          <circle
            key={seg.sev}
            cx="55"
            cy="55"
            r={radius}
            fill="none"
            stroke={seg.color}
            strokeWidth="12"
            strokeDasharray={`${seg.dash} ${circumference - seg.dash}`}
            strokeDashoffset={-seg.offset}
            transform="rotate(-90 55 55)"
          />
        ))}
        <text x="55" y="53" textAnchor="middle" className="donut-score-text">
          {score}
        </text>
        <text x="55" y="69" textAnchor="middle" className="donut-score-label">
          / 100
        </text>
      </svg>
      <div className="risk-level-meta">
        <span className="risk-caption">Risk score</span>
        <span className={`risk-level-badge risk-level-${level}`}>{level}</span>
      </div>
    </div>
  )
}
