import { SEVERITY_RANK } from './editorMarkers'

const CATEGORY_ORDER = ['security', 'bug', 'performance', 'style']

export function sortFindings(findings = [], sortBy = 'severity') {
  if (!Array.isArray(findings)) {
    return []
  }
  const copy = [...findings]
  copy.sort((a, b) => {
    if (sortBy === 'line') {
      const lineA = typeof a?.line_start === 'number' ? a.line_start : Number.MAX_SAFE_INTEGER
      const lineB = typeof b?.line_start === 'number' ? b.line_start : Number.MAX_SAFE_INTEGER
      if (lineA !== lineB) {
        return lineA - lineB
      }
    } else if (sortBy === 'category') {
      const catA = String(a?.category || '')
      const catB = String(b?.category || '')
      const cmp = catA.localeCompare(catB)
      if (cmp !== 0) {
        return cmp
      }
    }

    const rankA = SEVERITY_RANK[String(a?.severity || 'info').toLowerCase()] ?? 0
    const rankB = SEVERITY_RANK[String(b?.severity || 'info').toLowerCase()] ?? 0
    if (rankA !== rankB) {
      return rankB - rankA
    }

    const lineA = typeof a?.line_start === 'number' ? a.line_start : Number.MAX_SAFE_INTEGER
    const lineB = typeof b?.line_start === 'number' ? b.line_start : Number.MAX_SAFE_INTEGER
    return lineA - lineB
  })
  return copy
}

export function groupFindings(findings = [], groupBy = 'none') {
  if (!Array.isArray(findings) || findings.length === 0) {
    return []
  }

  if (groupBy === 'none') {
    return [{ key: 'all', label: 'All findings', items: findings }]
  }

  const buckets = new Map()
  for (const item of findings) {
    let key = 'other'
    if (groupBy === 'severity') {
      key = String(item?.severity || 'info').toLowerCase()
    } else if (groupBy === 'category') {
      key = String(item?.category || 'other').toLowerCase()
    } else if (groupBy === 'source') {
      key = String(item?.source || 'llm').toLowerCase()
    }
    if (!buckets.has(key)) {
      buckets.set(key, [])
    }
    buckets.get(key).push(item)
  }

  const keys = Array.from(buckets.keys())
  if (groupBy === 'severity') {
    keys.sort((a, b) => (SEVERITY_RANK[b] ?? 0) - (SEVERITY_RANK[a] ?? 0))
  } else if (groupBy === 'category') {
    keys.sort((a, b) => {
      const idxA = CATEGORY_ORDER.indexOf(a)
      const idxB = CATEGORY_ORDER.indexOf(b)
      if (idxA !== -1 && idxB !== -1) return idxA - idxB
      if (idxA !== -1) return -1
      if (idxB !== -1) return 1
      return a.localeCompare(b)
    })
  } else {
    keys.sort((a, b) => a.localeCompare(b))
  }

  return keys.map((key) => ({
    key,
    label: key,
    items: buckets.get(key),
  }))
}
