import { lazy, Suspense } from 'react'

const LazyCodeMirrorView = lazy(() => import('./CodeMirrorView'))

function inferEditorLanguage(language, detectedLanguage, filename) {
  if (language && language !== 'auto') {
    return language
  }
  if (detectedLanguage && detectedLanguage !== 'auto') {
    return detectedLanguage
  }
  const lower = String(filename || '').toLowerCase()
  if (lower.endsWith('.ts') || lower.endsWith('.tsx') || lower.endsWith('.mts')) {
    return 'typescript'
  }
  if (lower.endsWith('.js') || lower.endsWith('.jsx') || lower.endsWith('.mjs')) {
    return 'javascript'
  }
  if (lower.endsWith('.py') || lower.endsWith('.pyi')) {
    return 'python'
  }
  return 'python'
}

export function CodeEditor({
  code,
  onChange,
  language = 'python',
  detectedLanguage = null,
  filename = '',
  mode = 'code',
  theme = 'light',
  disabled = false,
  placeholder = '',
  ariaLabel = 'Source code',
  findings = [],
  highlightedRange = null,
  onSelectFinding,
  wrapLines = false,
  showWhitespace = false,
  fontSize = 13,
  lineNumberStart = 1,
}) {
  const effectiveLanguage = inferEditorLanguage(language, detectedLanguage, filename)
  return (
    <div className={`editor-frame ${wrapLines ? 'editor-wrap-lines' : ''}`}>
      <Suspense
        fallback={
          <textarea
            id="code-editor"
            className="code-textarea"
            aria-label={ariaLabel}
            value={code}
            disabled={disabled}
            onChange={(e) => onChange?.(e.target.value)}
            placeholder={placeholder}
            spellCheck={false}
            style={{ fontSize: `${fontSize}px`, whiteSpace: wrapLines ? 'pre-wrap' : 'pre' }}
          data-line-number-start={lineNumberStart}
          />
        }
      >
        <LazyCodeMirrorView
          code={code}
          onChange={onChange}
          language={effectiveLanguage}
          mode={mode}
          theme={theme}
          disabled={disabled}
          placeholder={placeholder}
          ariaLabel={ariaLabel}
          findings={findings}
          highlightedRange={highlightedRange}
          onSelectFinding={onSelectFinding}
          wrapLines={wrapLines}
          showWhitespace={showWhitespace}
          fontSize={fontSize}
          lineNumberStart={lineNumberStart}
        />
      </Suspense>
    </div>
  )
}
