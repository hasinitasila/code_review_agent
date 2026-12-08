import { describe, expect, it } from 'vitest'
import {
  computeReplayDelayMs,
  formatElapsed,
  parseCooldownSeconds,
} from '../lib/reviewHelpers'

describe('reviewHelpers', () => {
  describe('computeReplayDelayMs', () => {
    it('returns default 90ms when timestamps are missing', () => {
      expect(computeReplayDelayMs({}, {}, 1)).toBe(90)
      expect(computeReplayDelayMs({}, {}, 2)).toBe(45)
    })

    it('clamps gap between 25ms and 1500ms and scales by speedMultiplier', () => {
      const t0 = { data: { timestamp: '2026-01-01T00:00:00.000Z' } }
      const tFast = { data: { timestamp: '2026-01-01T00:00:00.005Z' } }
      const tMid = { data: { timestamp: '2026-01-01T00:00:00.400Z' } }
      const tSlow = { data: { timestamp: '2026-01-01T00:00:10.000Z' } }

      expect(computeReplayDelayMs(t0, tFast, 1)).toBe(25)
      expect(computeReplayDelayMs(t0, tFast, 2)).toBe(15)
      expect(computeReplayDelayMs(t0, tMid, 1)).toBe(400)
      expect(computeReplayDelayMs(t0, tMid, 2)).toBe(200)
      expect(computeReplayDelayMs(t0, tSlow, 1)).toBe(1500)
      expect(computeReplayDelayMs(t0, tSlow, 2)).toBe(750)
    })
  })

  describe('parseCooldownSeconds', () => {
    it('parses fractional seconds and rounds up to at least 1', () => {
      expect(
        parseCooldownSeconds('Please wait 2.1s before starting another review.'),
      ).toBe(3)
      expect(parseCooldownSeconds('Wait 0.2s')).toBe(1)
      expect(parseCooldownSeconds('Wait 4s')).toBe(4)
    })

    it('falls back to 3 when no seconds pattern is present', () => {
      expect(parseCooldownSeconds('Rate limited')).toBe(3)
      expect(parseCooldownSeconds('')).toBe(3)
    })
  })

  describe('formatElapsed', () => {
    it('formats milliseconds to one decimal place in seconds', () => {
      expect(formatElapsed(0)).toBe('0.0s')
      expect(formatElapsed(1250)).toBe('1.3s')
      expect(formatElapsed(-5)).toBe('0.0s')
      expect(formatElapsed(null)).toBe('0.0s')
    })
  })
})
