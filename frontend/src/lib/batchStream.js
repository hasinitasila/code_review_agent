import { StreamHttpError } from './reviewStream'
import { createSseParser } from './sseParser'

export async function startBatchStream({
  apiBaseUrl = '',
  files,
  signal,
  onEvent,
  onActivity,
}) {
  const response = await fetch(`${apiBaseUrl}/review/batch/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ files }),
    signal,
  })

  if (!response.ok) {
    let detail = `Request failed with HTTP ${response.status}.`
    try {
      const contentType = response.headers.get('content-type') || ''
      if (contentType.includes('application/json')) {
        const body = await response.json()
        if (body?.detail) {
          detail =
            typeof body.detail === 'string'
              ? body.detail
              : JSON.stringify(body.detail)
        }
      } else {
        const text = await response.text()
        if (text.trim()) {
          detail = text.trim()
        }
      }
    } catch {
      // Fallback to status message
    }
    throw new StreamHttpError(response.status, detail)
  }

  if (!response.body) {
    throw new Error('Streaming response body is unavailable.')
  }

  let sawTerminal = false
  const parser = createSseParser({
    onComment: () => {
      onActivity?.()
    },
    onEvent: (evt) => {
      onActivity?.()
      if (evt.event === 'batch_done' || evt.event === 'error') {
        sawTerminal = true
      }
      onEvent?.(evt)
    },
  })

  const reader = response.body.getReader()
  const decoder = new TextDecoder()

  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) {
        break
      }
      parser.push(decoder.decode(value, { stream: true }))
    }
    const tail = decoder.decode()
    if (tail) {
      parser.push(tail)
    }
    parser.finish()
  } finally {
    try {
      reader.releaseLock()
    } catch {
      // Already released
    }
  }

  if (!sawTerminal && !signal?.aborted) {
    throw new Error('Batch stream ended unexpectedly before completion.')
  }
}
