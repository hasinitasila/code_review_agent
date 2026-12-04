import { createSseParser } from './sseParser'

export class StreamHttpError extends Error {
  constructor(status, message) {
    super(message)
    this.name = 'StreamHttpError'
    this.status = status
  }
}

export async function startReviewStream({
  apiBaseUrl = '',
  request,
  signal,
  onEvent,
  onActivity,
}) {
  const response = await fetch(`${apiBaseUrl}/review/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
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
      // Fall back to status message
    }
    throw new StreamHttpError(response.status, detail)
  }

  if (!response.body) {
    throw new Error('Streaming response body is unavailable.')
  }

  let sawTerminalEvent = false
  const parser = createSseParser({
    onComment: () => {
      if (onActivity) {
        onActivity()
      }
    },
    onEvent: (evt) => {
      if (onActivity) {
        onActivity()
      }
      if (
        evt.event === 'result' ||
        evt.event === 'done' ||
        evt.event === 'error'
      ) {
        sawTerminalEvent = true
      }
      if (onEvent) {
        onEvent(evt)
      }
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
      const text = decoder.decode(value, { stream: true })
      parser.push(text)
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
      // Reader already released
    }
  }

  if (!sawTerminalEvent && !signal?.aborted) {
    throw new Error('Stream ended unexpectedly before the review completed.')
  }
}
