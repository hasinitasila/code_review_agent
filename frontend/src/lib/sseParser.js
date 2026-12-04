/**
 * Parse a single SSE message block into `{ event, data, rawData }`.
 * Returns `null` for empty blocks or comment-only blocks (e.g. `: ping`).
 */
export function parseSseBlock(block) {
  const lines = block.split('\n')
  let eventName = 'message'
  const dataLines = []

  for (const rawLine of lines) {
    if (!rawLine || rawLine.startsWith(':')) {
      continue
    }
    const colonIdx = rawLine.indexOf(':')
    const field = colonIdx === -1 ? rawLine : rawLine.slice(0, colonIdx)
    let value = colonIdx === -1 ? '' : rawLine.slice(colonIdx + 1)
    if (value.startsWith(' ')) {
      value = value.slice(1)
    }

    if (field === 'event') {
      eventName = value.trim() || 'message'
    } else if (field === 'data') {
      dataLines.push(value)
    }
  }

  if (dataLines.length === 0) {
    return null
  }

  const rawData = dataLines.join('\n')
  let parsedData = rawData
  try {
    parsedData = JSON.parse(rawData)
  } catch {
    // Keep raw string if payload is not JSON
  }

  return {
    event: eventName,
    data: parsedData,
    rawData,
  }
}

/**
 * Pure parser turning raw SSE text into structured `{ event, data, rawData }` items.
 * Accepts CRLF/LF, strips a leading UTF-8 BOM, ignores `:` comment lines, and joins multi-line `data:`.
 */
export function parseSseText(text) {
  if (!text || typeof text !== 'string') {
    return []
  }

  const normalized = text
    .replace(/^\uFEFF/, '')
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')

  const blocks = normalized.split(/\n{2,}/)
  const parsed = []
  for (const block of blocks) {
    const item = parseSseBlock(block)
    if (item) {
      parsed.push(item)
    }
  }
  return parsed
}
