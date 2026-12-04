/**
 * Parse a single SSE message block into `{ event, data, rawData }`.
 * Returns `null` for empty blocks or comment-only blocks (e.g. `: ping`).
 */
export function parseSseBlock(block, onComment) {
  const lines = block.split('\n')
  let eventName = 'message'
  const dataLines = []

  for (const rawLine of lines) {
    if (!rawLine) {
      continue
    }
    if (rawLine.startsWith(':')) {
      if (onComment) {
        onComment(rawLine)
      }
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
 * Create an incremental SSE parser that handles arbitrary chunk splits,
 * BOM stripping, CRLF/LF normalization, multi-line data, and `:` comments.
 */
export function createSseParser({ onEvent, onComment } = {}) {
  let buffer = ''
  let firstChunk = true

  function emitBlock(block) {
    const parsed = parseSseBlock(block, onComment)
    if (parsed && onEvent) {
      onEvent(parsed)
    }
  }

  function drainBlocks() {
    let boundaryIdx = buffer.indexOf('\n\n')
    while (boundaryIdx !== -1) {
      const block = buffer.slice(0, boundaryIdx)
      buffer = buffer.slice(boundaryIdx + 2)
      // Consume any extra consecutive blank lines cleanly
      while (buffer.startsWith('\n')) {
        buffer = buffer.slice(1)
      }
      if (block.trim()) {
        emitBlock(block)
      }
      boundaryIdx = buffer.indexOf('\n\n')
    }
  }

  return {
    push(chunk) {
      if (!chunk || typeof chunk !== 'string') {
        return
      }
      let text = chunk
      if (firstChunk) {
        firstChunk = false
        text = text.replace(/^\uFEFF/, '')
      }

      // Hold a trailing '\r' across chunk boundaries so '\r' + '\n' does not split into '\n\n'
      const combined = buffer + text
      let trailingCr = ''
      let processPart = combined
      if (combined.endsWith('\r')) {
        trailingCr = '\r'
        processPart = combined.slice(0, -1)
      }

      buffer =
        processPart.replace(/\r\n/g, '\n').replace(/\r/g, '\n') + trailingCr
      drainBlocks()
    },

    finish() {
      if (buffer.endsWith('\r')) {
        buffer = `${buffer.slice(0, -1)}\n`
      }
      buffer = buffer.replace(/\r\n/g, '\n').replace(/\r/g, '\n')
      drainBlocks()
      if (buffer.trim()) {
        emitBlock(buffer)
      }
      buffer = ''
    },
  }
}

/**
 * Pure parser turning raw SSE text into structured `{ event, data, rawData }` items.
 * Shares parsing logic with createSseParser.
 */
export function parseSseText(text) {
  if (!text || typeof text !== 'string') {
    return []
  }
  const parsed = []
  const parser = createSseParser({
    onEvent: (evt) => parsed.push(evt),
  })
  parser.push(text)
  parser.finish()
  return parsed
}
