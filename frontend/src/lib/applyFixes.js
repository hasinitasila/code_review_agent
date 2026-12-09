import { SEVERITY_RANK } from './editorMarkers'

function getSeverityRank(severity) {
  return SEVERITY_RANK[String(severity || 'info').toLowerCase()] ?? 0
}

function detectLineEnding(code) {
  return typeof code === 'string' && code.includes('\r\n') ? '\r\n' : '\n'
}

function splitPreservingLines(code) {
  if (typeof code !== 'string' || code.length === 0) {
    return { lines: [], eol: '\n', hasTrailingNewline: false }
  }
  const eol = detectLineEnding(code)
  const hasTrailingNewline = code.endsWith('\n')
  const normalized = code.replace(/\r\n/g, '\n')
  const raw = normalized.split('\n')
  if (hasTrailingNewline && raw.length > 0 && raw[raw.length - 1] === '') {
    raw.pop()
  }
  return { lines: raw, eol, hasTrailingNewline }
}

/**
 * Partition findings into applicable (safe, non-overlapping), conflicts, and skipped.
 * When line ranges overlap, keeps the higher-severity finding (tie: earlier in list).
 */
export function planFixes(code = '', findings = []) {
  const { lines } = splitPreservingLines(code)
  const lineCount = lines.length
  const candidates = []
  const skipped = []

  if (!Array.isArray(findings)) {
    return { applicable: [], conflicts: [], skipped: [] }
  }

  findings.forEach((finding, index) => {
    if (finding?.fix_validated === false) {
      skipped.push({ finding, reason: 'Suggested fix failed validation' })
      return
    }
    const fixed = finding?.fixed_code
    if (typeof fixed !== 'string' || !fixed.trim()) {
      skipped.push({ finding, reason: 'No fixed_code provided' })
      return
    }
    const lineStart = finding?.line_start
    const lineEnd = finding?.line_end ?? lineStart
    if (
      typeof lineStart !== 'number' ||
      typeof lineEnd !== 'number' ||
      lineStart < 1 ||
      lineEnd < lineStart ||
      lineEnd > lineCount
    ) {
      skipped.push({ finding, reason: 'Invalid or out-of-range line numbers' })
      return
    }
    candidates.push({
      finding,
      lineStart: Math.trunc(lineStart),
      lineEnd: Math.trunc(lineEnd),
      fixedCode: fixed.replace(/\r\n/g, '\n'),
      severityRank: getSeverityRank(finding.severity),
      order: index,
    })
  })

  // Highest severity first; tie-breaker: earlier in findings array
  candidates.sort((a, b) => {
    if (b.severityRank !== a.severityRank) {
      return b.severityRank - a.severityRank
    }
    return a.order - b.order
  })

  const chosen = []
  const conflicts = []

  for (const cand of candidates) {
    const overlapping = chosen.find(
      (item) => cand.lineStart <= item.lineEnd && cand.lineEnd >= item.lineStart,
    )
    if (overlapping) {
      conflicts.push({
        finding: cand.finding,
        conflictsWith: overlapping.finding,
        reason: `Overlaps lines ${overlapping.lineStart}-${overlapping.lineEnd} (${overlapping.finding.title})`,
      })
    } else {
      chosen.push(cand)
    }
  }

  chosen.sort((a, b) => a.lineStart - b.lineStart)

  return {
    applicable: chosen,
    conflicts,
    skipped,
  }
}

/**
 * Apply non-overlapping fixes bottom-to-top so line numbers remain valid.
 * Preserves original line endings (CRLF/LF) and trailing newline.
 */
export function applyFixes(code = '', applicable = []) {
  if (typeof code !== 'string') {
    return ''
  }
  if (!Array.isArray(applicable) || applicable.length === 0) {
    return code
  }

  const { lines, eol, hasTrailingNewline } = splitPreservingLines(code)
  const working = [...lines]

  const bottomToTop = [...applicable].sort((a, b) => b.lineStart - a.lineStart)
  for (const fix of bottomToTop) {
    const startIdx = fix.lineStart - 1
    const deleteCount = fix.lineEnd - fix.lineStart + 1
    const replacementLines = fix.fixedCode.split('\n')
    working.splice(startIdx, deleteCount, ...replacementLines)
  }

  const joined = working.join(eol)
  return hasTrailingNewline ? `${joined}${eol}` : joined
}

/**
 * Build a unified diff patch for all safe non-overlapping fixes.
 */
export function buildCombinedPatch(code = '', findings = [], filename = 'snippet.py') {
  const { applicable } = planFixes(code, findings)
  if (applicable.length === 0) {
    return ''
  }

  const { lines } = splitPreservingLines(code)
  const safeFile = filename || 'snippet.py'
  const hunks = []
  let lineDelta = 0

  for (const fix of applicable) {
    const ctxBeforeStart = Math.max(1, fix.lineStart - 3)
    const ctxAfterEnd = Math.min(lines.length, fix.lineEnd + 3)

    const beforeCtx = lines
      .slice(ctxBeforeStart - 1, fix.lineStart - 1)
      .map((l) => ` ${l}`)
    const removed = lines
      .slice(fix.lineStart - 1, fix.lineEnd)
      .map((l) => `-${l}`)
    const replacementLines = fix.fixedCode.split('\n')
    const added = replacementLines.map((l) => `+${l}`)
    const afterCtx = lines
      .slice(fix.lineEnd, ctxAfterEnd)
      .map((l) => ` ${l}`)

    const oldCount = beforeCtx.length + removed.length + afterCtx.length
    const newCount = beforeCtx.length + added.length + afterCtx.length
    const newStart = ctxBeforeStart + lineDelta
    lineDelta += added.length - removed.length

    hunks.push(
      `@@ -${ctxBeforeStart},${oldCount} +${newStart},${newCount} @@`,
      ...beforeCtx,
      ...removed,
      ...added,
      ...afterCtx,
    )
  }

  return [`--- a/${safeFile}`, `+++ b/${safeFile}`, ...hunks, ''].join('\n')
}
