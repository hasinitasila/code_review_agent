import { describe, expect, it } from 'vitest'
import { AVAILABLE_FIXTURES } from '../fixtures'
import { createSseParser, parseSseText } from '../lib/sseParser'

describe('parseSseText and incremental createSseParser', () => {
  it('strips a leading UTF-8 BOM, handles CRLF, ignores pings, and joins multi-line data', () => {
    const raw =
      '\uFEFF' +
      ': ping\r\n\r\n' +
      'event: started\r\n' +
      'data: {"id":"1","type":"started","agent":"orchestrator",\r\n' +
      'data: "message":"Hello"}\r\n\r\n' +
      ': keepalive comment\r\n' +
      'event: result\r\n' +
      'data: {"findings":[],"summary":"ok","degraded":false,"failed_agents":[]}\r\n\r\n'

    const events = parseSseText(raw)
    expect(events).toHaveLength(2)
    expect(events[0].event).toBe('started')
    expect(events[0].data).toEqual({
      id: '1',
      type: 'started',
      agent: 'orchestrator',
      message: 'Hello',
    })
    expect(events[1].event).toBe('result')
    expect(events[1].data.summary).toBe('ok')
  })

  it('produces identical events under awkward chunk splits (mid-CRLF, mid-JSON, pings, error event)', () => {
    const raw =
      '\uFEFF' +
      ': ping\r\n\r\n' +
      'event: started\r\n' +
      'data: {"id":"1","type":"started","agent":"orchestrator","message":"Begin"}\r\n\r\n' +
      ': heartbeat\r\n\r\n' +
      'event: finding\r\n' +
      'data: {"id":"2","type":"finding","agent":"bug_specialist",\r\n' +
      'data: "message":"Bug","data":{"id":"f1","category":"bug","severity":"medium","title":"Bug","description":"Desc","line_start":4,"line_end":4,"suggestion":"Fix","source":"llm"}}\r\n\r\n' +
      'event: error\r\n' +
      'data: {"id":"3","type":"error","agent":"orchestrator","message":"Stream failed"}\r\n\r\n'

    const comments = []
    const streamed = []
    const parser = createSseParser({
      onComment: (line) => comments.push(line),
      onEvent: (evt) => streamed.push(evt),
    })

    // Split into awkward 3-character chunks so CRLF, event names, and JSON all cross boundaries
    for (let i = 0; i < raw.length; i += 3) {
      parser.push(raw.slice(i, i + 3))
    }
    parser.finish()

    const expected = parseSseText(raw)
    expect(streamed).toEqual(expected)
    expect(streamed.map((e) => e.event)).toEqual(['started', 'finding', 'error'])
    expect(streamed[2].data.message).toBe('Stream failed')
    expect(comments).toEqual([': ping', ': heartbeat'])
  })

  it('parses recorded fixtures identically with parseSseText and createSseParser', () => {
    expect(AVAILABLE_FIXTURES.map((f) => f.id)).toContain('mock')
    expect(AVAILABLE_FIXTURES.map((f) => f.id)).toContain('gemini')

    for (const fixture of AVAILABLE_FIXTURES) {
      const fromText = parseSseText(fixture.rawText)
      const fromChunks = []
      const parser = createSseParser({
        onEvent: (evt) => fromChunks.push(evt),
      })
      for (let i = 0; i < fixture.rawText.length; i += 37) {
        parser.push(fixture.rawText.slice(i, i + 37))
      }
      parser.finish()

      expect(fromChunks).toEqual(fromText)
      expect(fromText[0].event).toBe('started')
      expect(fromText[fromText.length - 1].event).toBe('result')
    }
  })
})
