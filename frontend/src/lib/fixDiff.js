/**
 * Build a before/after diff and unified patch string for a finding's fixed_code.
 */
export function buildFixDiff({
  code = '',
  lineStart,
  lineEnd,
  fixedCode = '',
  filename = 'snippet.py',
}) {
  const sourceLines = typeof code === 'string' ? code.split('\n') : []
  const hasRange =
    typeof lineStart === 'number' && lineStart >= 1 && sourceLines.length > 0

  const start = hasRange ? Math.min(Math.trunc(lineStart), sourceLines.length) : 1
  const end = hasRange
    ? Math.min(
        Math.max(start, typeof lineEnd === 'number' ? Math.trunc(lineEnd) : start),
        sourceLines.length,
      )
    : 0

  const beforeLines = hasRange
    ? sourceLines.slice(start - 1, end).map((text, idx) => ({
        lineNumber: start + idx,
        text,
      }))
    : []

  const afterRaw =
    typeof fixedCode === 'string' && fixedCode.length > 0
      ? fixedCode.split('\n')
      : []

  const afterLines = afterRaw.map((text, idx) => ({
    lineNumber: start + idx,
    text,
  }))

  const safeFile = filename || 'snippet.py'
  const oldCount = beforeLines.length
  const newCount = afterLines.length
  const hunkHeader = `@@ -${start},${oldCount} +${start},${newCount} @@`

  const patchLines = [
    `--- a/${safeFile}`,
    `+++ b/${safeFile}`,
    hunkHeader,
    ...beforeLines.map((l) => `-${l.text}`),
    ...afterLines.map((l) => `+${l.text}`),
  ]

  return {
    beforeLines,
    afterLines,
    unifiedPatch: patchLines.join('\n'),
  }
}
