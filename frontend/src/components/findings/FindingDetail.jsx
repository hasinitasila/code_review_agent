import { useEffect, useMemo, useRef, useState } from 'react'
import { formatFindingMarkdown, formatLineRange } from '../../lib/findingsOrganizer'
import { buildFixDiff } from '../../lib/fixDiff'
import { splitSourceTags } from '../../lib/reviewReducer'
import { CodeEditor } from '../CodeEditor'
import { SEVERITY_META } from './severityMeta'

function LinkedDescription({ text, title = '' }) {
  const chunks = String(text || '').split(/(https?:\/\/[^\s)]+)/g)
  return chunks.map((chunk, index) => {
    if (!/^https?:\/\//i.test(chunk)) return <span key={index}>{chunk}</span>
    let label = 'Reference docs ↗'
    try {
      const host = new URL(chunk).hostname.toLowerCase()
      const rule = String(title).match(/\b(B\d{3}|S\d{3}|[A-Z]{2,}\d{2,})\b/i)?.[0]
      if (host.includes('bandit')) label = `Bandit${rule ? ` ${rule}` : ''} docs ↗`
      else if (host.includes('ruff')) label = 'Ruff rule documentation ↗'
      else if (host.includes('owasp')) label = 'OWASP guidance ↗'
    } catch {
      // Keep a generic label for malformed links.
    }
    return <a key={index} href={chunk} target="_blank" rel="noreferrer">{label}</a>
  })
}

export function FindingDetail({
  finding,
  code = '',
  filename = 'snippet.py',
  onJumpToLines,
  onApplyFix,
  onDismiss,
  onBack,
  onPrevious,
  onNext,
  findingIndex = 0,
  findingCount = 0,
  theme = 'light',
}) {
  const [copiedMode, setCopiedMode] = useState('')
  const [codeTab, setCodeTab] = useState('problem')
  const [diffMode, setDiffMode] = useState('unified')
  const [wrapLines, setWrapLines] = useState(() => { try { return window.localStorage.getItem('codereview_finding_wrap') === 'true' } catch { return false } })
  const [fontSize, setFontSize] = useState(() => { try { return Math.max(11, Math.min(20, Number(window.localStorage.getItem('codereview_finding_font') || 13))) } catch { return 13 } })
  const titleRef = useRef(null)
  const diffData = useMemo(() => {
    if (!finding?.fixed_code || finding?.fix_validated === false) return null
    return buildFixDiff({ code, lineStart: finding.line_start, lineEnd: finding.line_end, fixedCode: finding.fixed_code, filename: finding.file || filename })
  }, [code, filename, finding])

  useEffect(() => {
    titleRef.current?.focus({ preventScroll: true })
  }, [finding?.id])
  useEffect(() => {
    try { window.localStorage.setItem('codereview_finding_wrap', String(wrapLines)) } catch { /* Storage may be disabled. */ }
  }, [wrapLines])
  useEffect(() => {
    try { window.localStorage.setItem('codereview_finding_font', String(fontSize)) } catch { /* Storage may be disabled. */ }
  }, [fontSize])

  if (!finding) return null

  const sev = SEVERITY_META[finding.severity] || SEVERITY_META.info
  const sources = splitSourceTags(finding.source)
  const effectiveFilename = finding.file || filename
  const codeLineLabel = finding.line_start ? `L${finding.line_start}${finding.line_end && finding.line_end !== finding.line_start ? `–${finding.line_end}` : ''}` : 'File level'
  const sourceLines = String(code || '').split('\n')
  const lineStart = Math.max(1, Number(finding.line_start || 1))
  const lineEnd = Math.min(sourceLines.length, Number(finding.line_end || finding.line_start || lineStart))
  const excerptStart = Math.max(1, lineStart - 4)
  const excerptEnd = Math.min(sourceLines.length, lineEnd + 4)
  const excerpt = sourceLines.length > 1 || code ? sourceLines.slice(excerptStart - 1, excerptEnd).map((text, index) => ({ line: excerptStart + index, text, flagged: excerptStart + index >= lineStart && excerptStart + index <= lineEnd })) : []
  const problemCode = excerpt.length ? excerpt.map(({ text }) => text).join('\n') : finding.evidence || ''
  const hasFix = Boolean(finding.fixed_code && finding.fix_validated !== false)
  const shownCode = codeTab === 'fix' ? (hasFix ? finding.fixed_code : '') : codeTab === 'diff' ? (diffData?.unifiedPatch || '') : problemCode
  const shownStart = codeTab === 'problem' ? (excerpt.length ? excerptStart : lineStart) : codeTab === 'diff' ? 1 : lineStart
  const shownEnd = codeTab === 'problem' && excerpt.length ? excerptEnd : codeTab === 'fix' && hasFix ? shownStart + String(shownCode).split('\n').length - 1 : (finding.line_end || finding.line_start || shownStart)
  const editorFinding = { ...finding, line_start: codeTab === 'problem' && excerpt.length ? lineStart - excerptStart + 1 : codeTab === 'fix' ? 1 : lineStart, line_end: codeTab === 'problem' && excerpt.length ? lineEnd - excerptStart + 1 : codeTab === 'fix' ? String(shownCode).split('\n').length : lineEnd }

  function handleTabKeyDown(event) {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    const tabs = ['problem', 'fix', 'diff']
    const index = tabs.indexOf(codeTab)
    const nextIndex = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length
    setCodeTab(tabs[nextIndex])
    event.currentTarget.parentElement?.querySelectorAll('[role="tab"]')[nextIndex]?.focus()
  }

  function jumpToFinding() {
    setCodeTab('problem')
    onJumpToLines?.(finding.line_start, finding.line_end)
  }

  async function handleCopyText(text, label) {
    if (!text) return
    try {
      await navigator.clipboard.writeText(text)
      setCopiedMode(label)
      setTimeout(() => setCopiedMode(''), 1800)
    } catch {
      setCopiedMode('unavailable')
      setTimeout(() => setCopiedMode(''), 1800)
    }
  }

  return (
    <section className="finding-detail-pane" aria-label={`Finding details: ${finding.title}`}>
      <div className="finding-detail-layout">
        <div className="finding-narrative">
          <button type="button" className="btn-secondary btn-compact finding-mobile-back" onClick={onBack}>← All findings</button>
          <div className="finding-card-top">
            <div className="finding-pills"><span className={`severity-pill ${sev.className}`}><span aria-hidden="true">{sev.icon}</span>{sev.label}</span>{finding.verdict && <span className={`tag tag-verdict tag-verdict-${finding.verdict}`}>{finding.verdict}</span>}</div>
          </div>
          <h2 ref={titleRef} tabIndex={-1} className="finding-detail-title" title={finding.title || 'Untitled finding'}>{finding.title || 'Untitled finding'}</h2>
          <div className="finding-detail-meta">
            <span><small>File</small><code>{effectiveFilename || 'Unknown file'}</code></span>
            <span><small>Lines</small><button type="button" className="line-jump-btn" aria-label={`Jump to ${formatLineRange(finding.line_start, finding.line_end)}`} onClick={jumpToFinding}>{codeLineLabel} ↗</button></span>
            <span><small>Detected by</small><strong>{sources.length ? sources.map((source) => <span className={`detector-chip detector-${source}`} key={source}>{source}</span>) : 'Review agent'}</strong></span>
            <span><small>Category</small><strong>{finding.category || 'Uncategorized'}</strong></span>
            {finding.confidence != null && <span><small>Confidence</small><strong>{finding.confidence}</strong></span>}
            {finding.verdict && <span><small>Verdict</small><strong>{finding.verdict}</strong></span>}
          </div>
          {finding.description && <section className="finding-detail-section"><h3>What is this issue?</h3><p className="finding-description"><LinkedDescription text={finding.description} title={finding.title} /></p></section>}
          {finding.impact && <section className={`finding-detail-section finding-callout finding-impact sev-tone-${finding.severity || 'info'}`}><h3>Why this is a problem</h3><p>{finding.impact}</p></section>}
          {(finding.suggestion || finding.fix_validated === false || !finding.fixed_code) && <section className="finding-detail-section finding-callout finding-suggestion"><h3>How to fix it</h3>{finding.suggestion && <p>{finding.suggestion}</p>}{finding.fix_validated === false && <p className="finding-fix-note" role="status">Suggested fix failed validation and is withheld.</p>}{!finding.fixed_code && <p className="finding-fix-note">No automatic fix is available for this finding.</p>}</section>}
        </div>

        <div className="finding-code-column">
          <header className="finding-code-header"><strong>{effectiveFilename}</strong><span>{codeLineLabel}</span></header>
          <div className="finding-code-tabs" role="tablist" aria-label="Finding code views" onKeyDown={handleTabKeyDown}>
            <button type="button" id="finding-tab-problem" aria-controls="finding-code-panel" tabIndex={codeTab === 'problem' ? 0 : -1} role="tab" aria-selected={codeTab === 'problem'} onClick={() => setCodeTab('problem')}>Problem</button>
            <button type="button" id="finding-tab-fix" aria-controls="finding-code-panel" tabIndex={codeTab === 'fix' ? 0 : -1} role="tab" aria-selected={codeTab === 'fix'} onClick={() => setCodeTab('fix')}>Fix</button>
            <button type="button" id="finding-tab-diff" aria-controls="finding-code-panel" tabIndex={codeTab === 'diff' ? 0 : -1} role="tab" aria-selected={codeTab === 'diff'} onClick={() => setCodeTab('diff')}>Diff</button>
          </div>
          <div className="finding-code-toolbar">
            <div className="finding-code-actions">
              <button type="button" className="btn-secondary btn-compact" onClick={() => handleCopyText(shownCode, 'code')} title={`Copy the ${codeTab === 'problem' ? 'shown source snippet' : codeTab === 'fix' ? 'suggested fix' : 'unified diff'}`}>{copiedMode === 'code' ? 'Copied code' : 'Copy code'}</button>
              <button type="button" className="btn-secondary btn-compact" disabled={!hasFix} title={!hasFix ? 'No validated fix is available' : 'Copy suggested fix'} onClick={() => handleCopyText(finding.fixed_code, 'fix')}>{copiedMode === 'fix' ? 'Copied fix' : 'Copy fix'}</button>
              <button type="button" className="btn-secondary btn-compact" disabled={!diffData} title={!diffData ? 'A validated fix is required to create a diff' : 'Copy unified patch'} onClick={() => handleCopyText(diffData?.unifiedPatch, 'patch')}>{copiedMode === 'patch' ? 'Copied patch' : 'Copy as patch'}</button>
            </div>
            <div className="finding-editor-controls"><button type="button" className="btn-secondary btn-compact" aria-pressed={wrapLines} onClick={() => setWrapLines((value) => !value)} title="Toggle code wrapping">{wrapLines ? 'Unwrap' : 'Wrap lines'}</button><div className="finding-font-size" role="group" aria-label="Code font size"><button type="button" aria-label="Decrease code font size" title="Decrease code font size" disabled={fontSize <= 11} onClick={() => setFontSize((n) => Math.max(11, n - 1))}>−</button><span>{fontSize}px</span><button type="button" aria-label="Increase code font size" title="Increase code font size" disabled={fontSize >= 20} onClick={() => setFontSize((n) => Math.min(20, n + 1))}>+</button></div></div>
          </div>
          {codeTab === 'diff' && <div className="finding-diff-toggle" role="group" aria-label="Diff layout"><button type="button" aria-pressed={diffMode === 'unified'} onClick={() => setDiffMode('unified')}>Unified</button><button type="button" aria-pressed={diffMode === 'side-by-side'} onClick={() => setDiffMode('side-by-side')}>Side-by-side</button></div>}
          <div className={`finding-code-scroll ${wrapLines ? 'wrap-lines' : ''}`} id="finding-code-panel" role="tabpanel" aria-labelledby={`finding-tab-${codeTab}`} tabIndex={0} data-highlighted-range={codeTab === 'problem' && finding.line_start ? `${finding.line_start}-${finding.line_end || finding.line_start}` : undefined}>
            {codeTab === 'problem' && !problemCode && !code && <div className="finding-code-unavailable" role="status">Source code was not stored for this review. The finding details remain available.</div>}
            {codeTab === 'problem' && problemCode && !code && <p className="finding-privacy-note">Privacy mode: showing only the evidence saved with this finding.</p>}
            {codeTab === 'fix' && !hasFix && <div className="finding-code-unavailable" role="status"><div><strong>{finding.fix_validated === false ? 'This fix failed validation and is withheld.' : 'No automatic fix available for this finding.'}</strong>{finding.suggestion && <><p>Suggested steps:</p><ul><li>{finding.suggestion}</li></ul></>}</div></div>}
            {codeTab === 'diff' && !diffData && <div className="finding-code-unavailable" role="status"><div><strong>{finding.fix_validated === false ? 'This fix failed validation and is withheld.' : 'No automatic fix available for this finding.'}</strong>{finding.suggestion && <><p>Suggested steps:</p><ul><li>{finding.suggestion}</li></ul></>}</div></div>}
            {(codeTab === 'problem' && Boolean(problemCode) || codeTab === 'fix' && hasFix || codeTab === 'diff' && Boolean(diffData && diffMode === 'unified')) && <CodeEditor key={`${finding.id}-${codeTab}`} code={shownCode} language="auto" filename={effectiveFilename} mode={codeTab === 'diff' ? 'diff' : 'code'} theme={theme} disabled ariaLabel={codeTab === 'problem' ? 'Problem source code' : codeTab === 'fix' ? 'Suggested fix code' : 'Unified code diff'} findings={codeTab === 'problem' ? [{ ...editorFinding, line_start: lineStart - shownStart + 1, line_end: lineEnd - shownStart + 1 }] : []} highlightedRange={codeTab === 'problem' && excerpt.length ? { start: lineStart - excerptStart + 1, end: lineEnd - excerptStart + 1 } : codeTab === 'fix' && hasFix ? { start: 1, end: String(shownCode).split('\n').length } : null} lineNumberStart={shownStart} wrapLines={wrapLines} fontSize={fontSize} />}
            {codeTab === 'diff' && diffData && diffMode === 'side-by-side' && <div className="finding-side-by-side"><section><h3>Before</h3><CodeEditor code={diffData.beforeLines.map((line) => line.text).join('\n')} language="auto" filename={effectiveFilename} theme={theme} disabled ariaLabel="Code before the fix" lineNumberStart={diffData.beforeLines[0]?.lineNumber || lineStart} wrapLines={wrapLines} fontSize={fontSize} /></section><section><h3>After</h3><CodeEditor code={diffData.afterLines.map((line) => line.text).join('\n')} language="auto" filename={effectiveFilename} theme={theme} disabled ariaLabel="Code after the fix" lineNumberStart={diffData.afterLines[0]?.lineNumber || lineStart} wrapLines={wrapLines} fontSize={fontSize} /></section></div>}
          </div>
          {code && <details className="finding-context"><summary>In context · show full file</summary><div className="finding-context-editor"><CodeEditor code={code} language="auto" filename={effectiveFilename} theme={theme} disabled ariaLabel="Full source file context" findings={[finding]} highlightedRange={{ start: finding.line_start, end: finding.line_end || finding.line_start }} wrapLines={wrapLines} fontSize={fontSize} /></div></details>}
          <div className="finding-code-footer"><span>{effectiveFilename.split('.').pop()?.toUpperCase() || 'CODE'}</span><span>{shownCode ? `L${shownStart}–L${shownEnd}` : 'No code shown'}</span><span>{wrapLines ? 'Wrapped' : 'Scrollable'} · {fontSize}px</span></div>
        </div>
      </div>
      {copiedMode && <div className="finding-copy-status" role="status" aria-live="polite">{copiedMode === 'unavailable' ? 'Clipboard access is unavailable.' : copiedMode === 'markdown' ? 'Report copied.' : 'Code copied.'}</div>}
      <footer className="finding-detail-actionbar">
        <div className="finding-action-navigation"><button type="button" className="btn-secondary btn-compact" aria-label="Previous finding" title="Previous finding" disabled={!onPrevious} onClick={onPrevious}>↑ Previous</button><span aria-live="polite" aria-atomic="true">{findingCount ? `${findingIndex + 1} of ${findingCount}` : ''}</span><button type="button" className="btn-secondary btn-compact" aria-label="Next finding" title="Next finding" disabled={!onNext} onClick={onNext}>Next ↓</button></div>
        <div className="finding-action-buttons">
          {onDismiss && <button type="button" className="btn-secondary btn-compact finding-dismiss-btn" onClick={() => onDismiss(finding)}>Dismiss as false positive</button>}
          <button type="button" className={`btn-${onApplyFix && hasFix ? 'secondary' : 'primary'} btn-compact`} onClick={() => handleCopyText(formatFindingMarkdown(finding, effectiveFilename), 'markdown')}>{copiedMode === 'markdown' ? 'Copied report' : 'Copy as Markdown'}</button>
          {onApplyFix && hasFix && <button type="button" className="btn-primary btn-compact" onClick={() => onApplyFix(finding)}>Apply this fix</button>}
        </div>
      </footer>
    </section>
  )
}
