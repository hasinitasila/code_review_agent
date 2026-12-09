import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { FindingsTab } from '../components/FindingsTab'

function makeState(resultOverrides = {}) {
  return {
    status: 'done',
    events: [],
    liveFindings: [],
    warnings: [],
    verifyMeta: null,
    result: {
      findings: [
        {
          id: 'f-sec',
          category: 'security',
          severity: 'high',
          title: 'SQL injection via f-string',
          description: 'Interpolated SQL query.',
          line_start: 12,
          line_end: 12,
          suggestion: 'Use parameterized queries.',
          fixed_code: 'cur.execute("SELECT * FROM u WHERE id = ?", (uid,))',
          source: 'llm',
          evidence: 'cur.execute(f"SELECT * FROM u WHERE id = {uid}")',
          confidence: 'high',
          impact: 'Arbitrary database read/write.',
          verdict: 'confirmed',
          fix_validated: true,
          tags: ['sql', 'input-validation'],
          file: 'db.py',
        },
        {
          id: 'f-bug',
          category: 'bug',
          severity: 'medium',
          title: 'Bare except clause',
          description: 'Catches SystemExit.',
          line_start: 4,
          line_end: 4,
          suggestion: 'Catch Exception.',
          fixed_code: 'except Exception:',
          source: 'ruff',
          verdict: 'likely',
          fix_validated: false,
          tags: ['error-handling'],
          file: 'app.py',
        },
      ],
      uncertain_findings: [
        {
          id: 'u-1',
          category: 'performance',
          severity: 'low',
          title: 'Possible repeated lookup',
          description: 'May scan list inside helper.',
          line_start: 20,
          line_end: 22,
          suggestion: 'Use a set.',
          source: 'llm',
          verdict: 'uncertain',
        },
      ],
      summary: 'Found 2 issues.',
      counts_by_severity: { high: 1, medium: 1 },
      counts_by_category: { security: 1, bug: 1 },
      degraded: false,
      failed_agents: [],
      warnings: [],
      coverage: {
        chunks_total: 6,
        chunks_reviewed: 4,
        chars_total: 12000,
        chars_reviewed: 8000,
        truncated: true,
      },
      ...resultOverrides,
    },
  }
}

describe('FindingsTab split components', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('filters by source, verdict, tag, file, and sorts by line', () => {
    render(<FindingsTab state={makeState()} code={'\n'.repeat(25)} filename="app.py" />)

    expect(screen.getAllByRole('article')).toHaveLength(2)

    // Coverage banner
    expect(screen.getByText(/reviewed 4 of 6 chunks/i)).toBeInTheDocument()

    // Filter by source = static
    fireEvent.click(screen.getByRole('button', { name: /Filters/i }))
    fireEvent.change(screen.getByLabelText('Filter by source'), {
      target: { value: 'static' },
    })
    expect(screen.getAllByRole('article')).toHaveLength(1)
    expect(screen.getByText('Bare except clause')).toBeInTheDocument()

    // Reset and filter by verdict = confirmed
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    fireEvent.click(screen.getByRole('button', { name: /Filters/i }))
    fireEvent.change(screen.getByLabelText('Filter by verdict'), {
      target: { value: 'confirmed' },
    })
    expect(screen.getAllByRole('article')).toHaveLength(1)
    expect(screen.getByText('SQL injection via f-string')).toBeInTheDocument()

    // Reset and filter by tag = error-handling
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    fireEvent.click(screen.getByRole('button', { name: /Filters/i }))
    fireEvent.change(screen.getByLabelText('Filter by tag'), {
      target: { value: 'error-handling' },
    })
    expect(screen.getAllByRole('article')).toHaveLength(1)

    // Reset and filter by file = db.py
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    fireEvent.click(screen.getByRole('button', { name: /Filters/i }))
    fireEvent.change(screen.getByLabelText('Filter by file'), {
      target: { value: 'db.py' },
    })
    expect(screen.getAllByRole('article')).toHaveLength(1)

    // Reset and sort by line (line 4 before line 12)
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
    fireEvent.click(screen.getByRole('button', { name: 'View ▾' }))
    fireEvent.change(screen.getByLabelText('Sort findings by'), {
      target: { value: 'line' },
    })
    const articles = screen.getAllByRole('article')
    expect(within(articles[0]).getByText('Bare except clause')).toBeInTheDocument()
    expect(within(articles[1]).getByText('SQL injection via f-string')).toBeInTheDocument()
  })

  it('expands detail on click and keyboard j/k + Enter, withholds invalid fix, and shows uncertain section', async () => {
    const onJumpToLines = vi.fn()
    render(
      <FindingsTab
        state={makeState()}
        code={'\n'.repeat(25)}
        filename="app.py"
        onJumpToLines={onJumpToLines}
      />,
    )

    // Uncertain observations collapsed section
    expect(screen.getByText('Uncertain observations')).toBeInTheDocument()
    expect(screen.getByText('Unverified')).toBeInTheDocument()

    // Keyboard navigation: j moves focus to second row (f-bug), Enter opens detail
    const listbox = screen.getByRole('listbox', { name: 'Findings list' })
    fireEvent.keyDown(listbox, { key: 'j' })
    fireEvent.keyDown(listbox, { key: 'Enter' })

    expect(
      screen.getByRole('region', { name: 'Finding details: Bare except clause' }),
    ).toBeInTheDocument()
    expect(
      screen.getByText(/Suggested fix failed validation and is withheld/i),
    ).toBeInTheDocument()

    // Click first row (f-sec) to open validated detail with impact, evidence, and Copy as Markdown
    fireEvent.click(screen.getByText('SQL injection via f-string'))
    const detail = screen.getByRole('region', {
      name: 'Finding details: SQL injection via f-string',
    })
    expect(within(detail).getByText(/Arbitrary database read\/write/i)).toBeInTheDocument()
    expect(document.querySelector('[data-highlighted-range="12-12"]')).toBeInTheDocument()
    expect(within(detail).getByRole('button', { name: 'Copy as Markdown' })).toBeInTheDocument()
    expect(within(detail).getByRole('button', { name: 'Copy as patch' })).toBeInTheDocument()

    fireEvent.click(within(detail).getByRole('tab', { name: 'Fix' }))
    const fixedEditor = await within(detail).findByRole('textbox', { name: 'Suggested fix code' })
    expect(fixedEditor.textContent).toContain('SELECT * FROM u WHERE id = ?')
    fireEvent.click(within(detail).getByRole('tab', { name: 'Diff' }))
    const diffEditor = await within(detail).findByRole('textbox', { name: 'Unified code diff' })
    expect(diffEditor.textContent).toContain('+++')
    fireEvent.click(within(detail).getByRole('button', { name: 'Side-by-side' }))
    expect(await within(detail).findByRole('textbox', { name: 'Code before the fix' })).toBeInTheDocument()
    expect(within(detail).getByRole('textbox', { name: 'Code after the fix' })).toBeInTheDocument()
  })

  it('renders legacy ReviewResult without new optional fields cleanly', () => {
    const legacyState = {
      status: 'done',
      events: [],
      liveFindings: [],
      warnings: [],
      verifyMeta: null,
      result: {
        findings: [
          {
            id: 'legacy-1',
            category: 'bug',
            severity: 'medium',
            title: 'Legacy bug',
            description: 'Old schema without verdict/evidence/tags.',
            line_start: 2,
            line_end: 2,
            suggestion: 'Fix it.',
            source: 'ruff',
          },
        ],
        summary: 'Legacy summary.',
        counts_by_severity: { medium: 1 },
        counts_by_category: { bug: 1 },
        degraded: false,
        failed_agents: [],
        warnings: [],
      },
    }

    render(<FindingsTab state={legacyState} code={'a = 1\nb = 2\n'} filename="old.py" />)
    expect(screen.getByText('Legacy bug')).toBeInTheDocument()
    expect(screen.queryByText('Uncertain observations')).not.toBeInTheDocument()
    expect(screen.queryByText(/Coverage notice/i)).not.toBeInTheDocument()
  })

  it('starts a fresh review from the completed findings view', () => {
    const onNewReview = vi.fn()
    render(<FindingsTab state={makeState()} code="print('reviewed')" onNewReview={onNewReview} />)

    fireEvent.click(screen.getByRole('button', { name: 'New review' }))

    expect(onNewReview).toHaveBeenCalledOnce()
  })
})
