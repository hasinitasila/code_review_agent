import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  clampSplitPercent,
  LAYOUT_STORAGE_KEY,
  readLayoutPreferences,
  useLayoutPreferences,
  writeLayoutPreferences,
} from '../hooks/useLayoutPreferences'
import { mapFindingsToMarkers } from '../lib/editorMarkers'
import { groupFindings, sortFindings } from '../lib/findingsOrganizer'
import { buildFixDiff } from '../lib/fixDiff'
import { computeRiskScore } from '../lib/riskScore'

function LayoutTestHarness() {
  const {
    splitPercent,
    traceCollapsed,
    setSplitPercent,
    toggleTraceCollapsed,
  } = useLayoutPreferences()
  return (
    <div>
      <span data-testid="split-val">{splitPercent}</span>
      <span data-testid="trace-val">{String(traceCollapsed)}</span>
      <button type="button" onClick={() => setSplitPercent(60)}>
        Set 60
      </button>
      <button type="button" onClick={toggleTraceCollapsed}>
        Toggle Trace
      </button>
    </div>
  )
}

describe('Step 10 pure helpers and layout persistence', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    window.localStorage.clear()
  })

  it('maps findings to gutter markers and clamped ranges with highest severity per line', () => {
    const findings = [
      { id: '1', severity: 'low', line_start: 2, line_end: 2, title: 'Style note' },
      { id: '2', severity: 'high', line_start: 2, line_end: 4, title: 'SQL injection' },
      { id: '3', severity: 'medium', line_start: 99, line_end: 120, title: 'OOB line' },
      { id: '4', severity: 'info', line_start: null, line_end: null, title: 'File level' },
    ]

    const { gutterMarkers, ranges } = mapFindingsToMarkers(findings, 10)
    expect(ranges).toHaveLength(3)
    expect(ranges[2].fromLine).toBe(10)
    expect(ranges[2].toLine).toBe(10)

    const line2 = gutterMarkers.get(2)
    expect(line2.severity).toBe('high')
    expect(line2.topFinding.id).toBe('2')
    expect(line2.findings).toHaveLength(2)
  })

  it('computes 0-100 risk score with severity weights and cap', () => {
    expect(computeRiskScore([])).toEqual({
      score: 0,
      level: 'clean',
      counts: { critical: 0, high: 0, medium: 0, low: 0, info: 0 },
      total: 0,
    })

    const sample = [
      { severity: 'critical' },
      { severity: 'high' },
      { severity: 'medium' },
      { severity: 'low' },
      { severity: 'info' },
    ]
    const res = computeRiskScore(sample)
    expect(res.score).toBe(40)
    expect(res.level).toBe('moderate')

    const manyCritical = Array.from({ length: 6 }, () => ({ severity: 'critical' }))
    const capped = computeRiskScore(manyCritical)
    expect(capped.score).toBe(100)
    expect(capped.level).toBe('critical')
  })

  it('sorts and groups findings by severity, line, category, and source', () => {
    const items = [
      { id: 'a', severity: 'low', category: 'style', source: 'ruff', line_start: 10 },
      { id: 'b', severity: 'high', category: 'security', source: 'bandit', line_start: 3 },
      { id: 'c', severity: 'medium', category: 'bug', source: 'llm', line_start: 5 },
    ]

    expect(sortFindings(items, 'severity').map((x) => x.id)).toEqual(['b', 'c', 'a'])
    expect(sortFindings(items, 'line').map((x) => x.id)).toEqual(['b', 'c', 'a'])
    expect(sortFindings(items, 'category').map((x) => x.id)).toEqual(['c', 'b', 'a'])

    const byCat = groupFindings(items, 'category')
    expect(byCat.map((g) => g.key)).toEqual(['security', 'bug', 'style'])

    const bySrc = groupFindings(items, 'source')
    expect(bySrc.map((g) => g.key)).toEqual(['bandit', 'llm', 'ruff'])
  })

  it('builds before/after diff and unified patch for fixed_code', () => {
    const code = 'import os\npassword = "secret"\nprint(password)\n'
    const diff = buildFixDiff({
      code,
      lineStart: 2,
      lineEnd: 2,
      fixedCode: 'password = os.environ["PASSWORD"]',
      filename: 'app.py',
    })

    expect(diff.beforeLines).toEqual([{ lineNumber: 2, text: 'password = "secret"' }])
    expect(diff.afterLines).toEqual([
      { lineNumber: 2, text: 'password = os.environ["PASSWORD"]' },
    ])
    expect(diff.unifiedPatch).toContain('--- a/app.py')
    expect(diff.unifiedPatch).toContain('+++ b/app.py')
    expect(diff.unifiedPatch).toContain('-password = "secret"')
    expect(diff.unifiedPatch).toContain('+password = os.environ["PASSWORD"]')
  })

  it('persists splitPercent and traceCollapsed in localStorage and handles errors', () => {
    expect(clampSplitPercent(10)).toBe(30)
    expect(clampSplitPercent(95)).toBe(70)

    render(<LayoutTestHarness />)
    expect(screen.getByTestId('split-val')).toHaveTextContent('48')
    expect(screen.getByTestId('trace-val')).toHaveTextContent('false')

    fireEvent.click(screen.getByRole('button', { name: 'Set 60' }))
    fireEvent.click(screen.getByRole('button', { name: 'Toggle Trace' }))

    const stored = JSON.parse(window.localStorage.getItem(LAYOUT_STORAGE_KEY))
    expect(stored).toEqual({ splitPercent: 60, traceCollapsed: true })

    // Verify localStorage exception safety
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('Blocked')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('Blocked')
    })
    expect(readLayoutPreferences()).toEqual({ splitPercent: 48, traceCollapsed: false })
    expect(() => writeLayoutPreferences({ splitPercent: 50, traceCollapsed: false })).not.toThrow()
  })
})
