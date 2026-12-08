/**
 * Build a readable Markdown report from a ReviewResult (or partial live snapshot),
 * including degraded status and failed_agents when present.
 */
export function buildMarkdownReport({
  filename = 'snippet.py',
  result,
  findings = [],
}) {
  const lines = [`# Code Review Report — \`${filename}\``, '']

  if (result?.degraded) {
    const failedList =
      Array.isArray(result.failed_agents) && result.failed_agents.length > 0
        ? result.failed_agents.join(', ')
        : 'unknown'
    lines.push(
      `> **Partial review (degraded):** The following agent(s) did not complete: \`${failedList}\`. Static analysis findings are still included.`,
      '',
    )
  }

  if (result?.summary) {
    lines.push('## Summary', '', result.summary, '')
  }

  const sevCounts = result?.counts_by_severity || {}
  const catCounts = result?.counts_by_category || {}
  lines.push(
    '## Counts',
    '',
    `- **Total findings:** ${findings.length}`,
    `- **By severity:** high=${sevCounts.high || 0}, medium=${sevCounts.medium || 0}, low=${sevCounts.low || 0}` +
      (sevCounts.critical ? `, critical=${sevCounts.critical}` : '') +
      (sevCounts.info ? `, info=${sevCounts.info}` : ''),
    `- **By category:** bug=${catCounts.bug || 0}, security=${catCounts.security || 0}, performance=${catCounts.performance || 0}, style=${catCounts.style || 0}`,
    '',
    '## Findings',
    '',
  )

  if (findings.length === 0) {
    lines.push('No issues found.', '')
  } else {
    for (const f of findings) {
      const loc = f.line_start
        ? f.line_end && f.line_end !== f.line_start
          ? `Lines ${f.line_start}-${f.line_end}`
          : `Line ${f.line_start}`
        : 'File-level'
      lines.push(
        `### [${String(f.severity || 'info').toUpperCase()}] ${f.title}`,
        '',
        `- **Category:** ${f.category} · **Location:** ${loc} · **Source:** ${f.source || 'llm'}`,
        '',
        f.description || '',
        '',
        `**Suggestion:** ${f.suggestion || ''}`,
        '',
      )
      if (f.fixed_code) {
        const lower = String(filename || '').toLowerCase()
        const fenceLang =
          lower.endsWith('.ts') || lower.endsWith('.tsx')
            ? 'typescript'
            : lower.endsWith('.js') || lower.endsWith('.jsx')
              ? 'javascript'
              : 'python'
        lines.push(`\`\`\`${fenceLang}`, f.fixed_code, '```', '')
      }
    }
  }

  return lines.join('\n')
}
