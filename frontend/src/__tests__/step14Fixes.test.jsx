import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { FindingsTab } from '../components/FindingsTab'
import { applyFixes, buildCombinedPatch, planFixes } from '../lib/applyFixes'

describe('Step 14a applyFixes and FindingsTab safe fix preview', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('plans non-overlapping fixes, resolves overlaps by severity/order, and skips empty fixed_code', () => {
    const code = 'line1\nline2\nline3\nline4\nline5\n'
    const findings = [
      { id: '1', severity: 'low', line_start: 2, line_end: 3, title: 'Low overlap', fixed_code: 'low_fix' },
      { id: '2', severity: 'high', line_start: 2, line_end: 2, title: 'High winner', fixed_code: 'high_fix' },
      { id: '3', severity: 'medium', line_start: 5, line_end: 5, title: 'No overlap', fixed_code: 'line5_fixed' },
      { id: '4', severity: 'medium', line_start: 1, line_end: 1, title: 'No fix', fixed_code: null },
    ]

    const plan = planFixes(code, findings)
    expect(plan.applicable.map((f) => f.finding.id)).toEqual(['2', '3'])
    expect(plan.conflicts).toHaveLength(1)
    expect(plan.conflicts[0].finding.id).toBe('1')
    expect(plan.conflicts[0].conflictsWith.id).toBe('2')
    expect(plan.skipped).toHaveLength(1)
    expect(plan.skipped[0].finding.id).toBe('4')
  })

  it('applies multi-line fixes bottom-to-top and preserves CRLF and trailing newline', () => {
    const crlfCode = 'a = 1\r\nb = 2\r\nc = 3\r\n'
    const findings = [
      { id: 'top', severity: 'high', line_start: 1, line_end: 1, title: 'Top', fixed_code: 'a = 10\na = 11' },
      { id: 'bot', severity: 'medium', line_start: 3, line_end: 3, title: 'Bottom', fixed_code: 'c = 30' },
    ]

    const { applicable } = planFixes(crlfCode, findings)
    const fixed = applyFixes(crlfCode, applicable)
    expect(fixed).toBe('a = 10\r\na = 11\r\nb = 2\r\nc = 30\r\n')
  })

  it('builds a unified diff patch with headers and hunks', () => {
    const code = 'import os\npassword = "secret"\nprint(password)\n'
    const findings = [
      {
        id: 'sec1',
        severity: 'high',
        line_start: 2,
        line_end: 2,
        title: 'Hardcoded secret',
        fixed_code: 'password = os.environ["PASSWORD"]',
      },
    ]

    const patch = buildCombinedPatch(code, findings, 'app.py')
    expect(patch).toContain('--- a/app.py')
    expect(patch).toContain('+++ b/app.py')
    expect(patch).toContain('@@ -1,3 +1,3 @@')
    expect(patch).toContain('-password = "secret"')
    expect(patch).toContain('+password = os.environ["PASSWORD"]')
  })

  it('opens safe fixes preview without modifying editor until confirmed', () => {
    const onReplace = vi.fn()
    const code = 'x = eval("1")\n'
    const state = {
      status: 'done',
      warnings: [],
      liveFindings: [],
      result: {
        findings: [
          {
            id: 'f1',
            category: 'security',
            severity: 'high',
            title: 'Unsafe eval',
            description: 'Avoid eval',
            line_start: 1,
            line_end: 1,
            suggestion: 'Use literal_eval',
            fixed_code: 'x = ast.literal_eval("1")',
            source: 'llm',
          },
        ],
        summary: '1 issue',
        counts_by_severity: { high: 1 },
        counts_by_category: { security: 1 },
      },
    }

    render(
      <FindingsTab
        state={state}
        code={code}
        filename="app.py"
        onJumpToLines={vi.fn()}
        onReplaceEditorCode={onReplace}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Apply all safe fixes' }))
    expect(screen.getByRole('region', { name: 'Safe fixes preview' })).toBeInTheDocument()
    expect(
      screen.getByText(/Fixes are suggested by an AI and unverified, review before use/i),
    ).toBeInTheDocument()
    expect(onReplace).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Replace editor content' }))
    expect(onReplace).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Confirm replace' }))
    expect(onReplace).toHaveBeenCalledWith('x = ast.literal_eval("1")\n')
  })
})
