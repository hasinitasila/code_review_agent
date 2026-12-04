import { describe, expect, it } from 'vitest'
import { AVAILABLE_FIXTURES } from '../fixtures'
import { parseSseText } from '../lib/sseParser'

describe('parseSseText', () => {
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

  it('parses recorded fixtures cleanly through the final result event', () => {
    expect(AVAILABLE_FIXTURES.map((f) => f.id)).toEqual(['mock', 'gemini'])

    for (const fixture of AVAILABLE_FIXTURES) {
      const events = parseSseText(fixture.rawText)
      expect(events.length).toBeGreaterThan(10)
      expect(events[0].event).toBe('started')
      expect(events[events.length - 1].event).toBe('result')
    }
  })
})
