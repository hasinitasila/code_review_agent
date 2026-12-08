export const SEVERITY_RANK = {
  critical: 5,
  high: 4,
  medium: 3,
  low: 2,
  info: 1,
}

function getSeverityRank(severity) {
  return SEVERITY_RANK[String(severity || 'info').toLowerCase()] ?? 0
}

/**
 * Map findings to per-line gutter markers and flagged line ranges.
 * Clamps line numbers to [1, lineCount].
 */
export function mapFindingsToMarkers(findings = [], lineCount = 1) {
  const safeMaxLine = Math.max(1, Number(lineCount) || 1)
  const gutterMap = new Map()
  const ranges = []

  if (!Array.isArray(findings)) {
    return { gutterMarkers: gutterMap, ranges }
  }

  for (const finding of findings) {
    if (!finding || typeof finding.line_start !== 'number' || finding.line_start < 1) {
      continue
    }

    const fromLine = Math.min(Math.max(1, Math.trunc(finding.line_start)), safeMaxLine)
    const rawEnd =
      typeof finding.line_end === 'number' && finding.line_end >= fromLine
        ? Math.trunc(finding.line_end)
        : fromLine
    const toLine = Math.min(Math.max(fromLine, rawEnd), safeMaxLine)
    const severity = String(finding.severity || 'info').toLowerCase()

    ranges.push({
      fromLine,
      toLine,
      severity,
      findingId: finding.id || `${fromLine}-${finding.title || 'finding'}`,
      title: finding.title || 'Code review finding',
      finding,
    })

    const existing = gutterMap.get(fromLine)
    if (!existing) {
      gutterMap.set(fromLine, {
        line: fromLine,
        severity,
        topFinding: finding,
        findings: [finding],
      })
    } else {
      const nextFindings = [...existing.findings, finding]
      const isHigher = getSeverityRank(severity) > getSeverityRank(existing.severity)
      gutterMap.set(fromLine, {
        line: fromLine,
        severity: isHigher ? severity : existing.severity,
        topFinding: isHigher ? finding : existing.topFinding,
        findings: nextFindings,
      })
    }
  }

  return { gutterMarkers: gutterMap, ranges }
}
