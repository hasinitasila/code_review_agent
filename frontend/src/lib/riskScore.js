/**
 * Risk score formula (0-100):
 * Weighted sum of findings by severity:
 *   critical = 25, high = 10, medium = 4, low = 1, info = 0
 * Total score is capped at 100: Math.min(100, weightedSum).
 */
export const SEVERITY_WEIGHTS = {
  critical: 25,
  high: 10,
  medium: 4,
  low: 1,
  info: 0,
}

export const SEVERITY_ORDER = ['critical', 'high', 'medium', 'low', 'info']

export function computeRiskScore(findings = []) {
  const counts = {
    critical: 0,
    high: 0,
    medium: 0,
    low: 0,
    info: 0,
  }

  let weightedSum = 0
  if (Array.isArray(findings)) {
    for (const item of findings) {
      const sev = String(item?.severity || 'info').toLowerCase()
      if (Object.hasOwn(counts, sev)) {
        counts[sev] += 1
        weightedSum += SEVERITY_WEIGHTS[sev]
      } else {
        counts.info += 1
      }
    }
  }

  const score = Math.min(100, weightedSum)
  let level = 'clean'
  if (score >= 80) {
    level = 'critical'
  } else if (score >= 50) {
    level = 'high'
  } else if (score >= 20) {
    level = 'moderate'
  } else if (score > 0) {
    level = 'low'
  }

  return {
    score,
    level,
    counts,
    total: Array.isArray(findings) ? findings.length : 0,
  }
}
