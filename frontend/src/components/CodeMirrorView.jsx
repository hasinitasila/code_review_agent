import { useEffect, useRef } from 'react'
import { defaultKeymap, history, historyKeymap } from '@codemirror/commands'
import { javascript } from '@codemirror/lang-javascript'
import { python } from '@codemirror/lang-python'
import {
  defaultHighlightStyle,
  StreamLanguage,
  syntaxHighlighting,
} from '@codemirror/language'
import { Compartment, EditorState, StateEffect, StateField } from '@codemirror/state'
import {
  Decoration,
  EditorView,
  gutter,
  GutterMarker,
  highlightWhitespace,
  keymap,
  lineNumbers,
  placeholder as cmPlaceholder,
} from '@codemirror/view'
import { mapFindingsToMarkers } from '../lib/editorMarkers'

const diffLanguage = StreamLanguage.define({
  token(stream) {
    if (stream.sol()) {
      if (stream.match(/^(\+\+\+|---|diff |index )/)) {
        stream.skipToEnd()
        return 'meta'
      }
      if (stream.match(/^@@.*@@/)) {
        stream.skipToEnd()
        return 'keyword'
      }
      if (stream.match(/^\+/)) {
        stream.skipToEnd()
        return 'inserted'
      }
      if (stream.match(/^-/)) {
        stream.skipToEnd()
        return 'deleted'
      }
    }
    stream.skipToEnd()
    return null
  },
})

function getLanguageExtension(language, mode) {
  if (mode === 'diff') {
    return diffLanguage
  }
  switch (language) {
    case 'python':
      return python()
    case 'javascript':
      return javascript()
    case 'typescript':
      return javascript({ typescript: true })
    default:
      return []
  }
}

function createEditorTheme(theme, fontSize = 13, wrapLines = false) {
  return EditorView.theme(
    {
      '&': {
        height: '100%',
        backgroundColor: 'var(--surface-editor)',
        color: 'var(--text-primary)',
        fontFamily: 'var(--font-mono)',
        fontSize: `${fontSize}px`,
      },
      '.cm-scroller': {
        overflow: 'auto',
        lineHeight: '21px',
        fontFamily: 'var(--font-mono)',
      },
      '.cm-content': {
        padding: '10px 0 24px',
        minHeight: '100%',
        caretColor: 'var(--text-primary)',
      },
      '.cm-line': {
        padding: '0 12px',
        whiteSpace: wrapLines ? 'pre-wrap' : 'pre',
        overflowWrap: wrapLines ? 'anywhere' : 'normal',
      },
      '.cm-gutters': {
        backgroundColor: 'var(--surface-editor-gutter)',
        color: 'var(--text-muted)',
        borderRight: '1px solid var(--border-subtle)',
      },
      '.cm-lineNumbers .cm-gutterElement': {
        padding: '0 8px 0 10px',
        minWidth: '36px',
      },
      '.cm-activeLine': {
        backgroundColor: 'transparent',
      },
      '&.cm-focused': {
        outline: 'none',
      },
    },
    { dark: theme === 'dark' },
  )
}

const setMarkersEffect = StateEffect.define()
const setHighlightEffect = StateEffect.define()

class SeverityGutterMarker extends GutterMarker {
  constructor(info) {
    super()
    this.info = info
  }

  toDOM() {
    const el = document.createElement('button')
    el.type = 'button'
    el.className = `cm-sev-dot cm-sev-${this.info.severity}`
    const titles = this.info.findings.map((f) => f.title).filter(Boolean)
    const tip = titles.join(' | ') || 'Code review finding'
    el.title = tip
    el.setAttribute('aria-label', `Line ${this.info.line}: ${tip}`)
    return el
  }
}

const markersField = StateField.define({
  create() {
    return {
      gutterMarkers: new Map(),
      decorations: Decoration.none,
    }
  },
  update(value, tr) {
    for (const effect of tr.effects) {
      if (effect.is(setMarkersEffect)) {
        const { gutterMarkers, ranges } = effect.value
        const decos = []
        for (const r of ranges) {
          for (let ln = r.fromLine; ln <= r.toLine; ln += 1) {
            if (ln >= 1 && ln <= tr.state.doc.lines) {
              const lineObj = tr.state.doc.line(ln)
              if (lineObj.length > 0) {
                decos.push(
                  Decoration.mark({
                    class: `cm-finding-underline cm-finding-${r.severity}`,
                    attributes: { title: r.title },
                  }).range(lineObj.from, lineObj.to),
                )
              }
            }
          }
        }
        decos.sort((a, b) => a.from - b.from || a.to - b.to)
        return {
          gutterMarkers,
          decorations: Decoration.set(decos, true),
        }
      }
    }
    if (tr.docChanged) {
      return {
        gutterMarkers: value.gutterMarkers,
        decorations: value.decorations.map(tr.changes),
      }
    }
    return value
  },
  provide: (f) => EditorView.decorations.from(f, (v) => v.decorations),
})

const highlightField = StateField.define({
  create() {
    return Decoration.none
  },
  update(value, tr) {
    for (const effect of tr.effects) {
      if (effect.is(setHighlightEffect)) {
        const range = effect.value
        if (!range || !range.start) {
          return Decoration.none
        }
        const decos = []
        const start = Math.max(1, Math.min(range.start, tr.state.doc.lines))
        const end = Math.max(
          start,
          Math.min(range.end || start, tr.state.doc.lines),
        )
        for (let ln = start; ln <= end; ln += 1) {
          const lineObj = tr.state.doc.line(ln)
          decos.push(
            Decoration.line({
              class: 'highlight-line-active cm-highlight-line-active',
            }).range(lineObj.from),
          )
        }
        return Decoration.set(decos)
      }
    }
    if (tr.docChanged) {
      return value.map(tr.changes)
    }
    return value
  },
  provide: (f) => EditorView.decorations.from(f),
})

export default function CodeMirrorView({
  code,
  onChange,
  language,
  mode,
  theme,
  disabled,
  placeholder,
  ariaLabel,
  findings,
  highlightedRange,
  onSelectFinding,
  wrapLines = false,
  showWhitespace = false,
  fontSize = 13,
  lineNumberStart = 1,
}) {
  const containerRef = useRef(null)
  const viewRef = useRef(null)
  const onChangeRef = useRef(onChange)
  const onSelectFindingRef = useRef(onSelectFinding)
  const applyingExternalRef = useRef(false)
  const initialPropsRef = useRef({
    code,
    language,
    mode,
    theme,
    disabled,
    placeholder,
    ariaLabel,
    wrapLines,
    showWhitespace,
    fontSize,
    lineNumberStart,
  })

  const compartmentsRef = useRef({
    lang: new Compartment(),
    lineNumbers: new Compartment(),
    theme: new Compartment(),
    readOnly: new Compartment(),
    attrs: new Compartment(),
    placeholder: new Compartment(),
    whitespace: new Compartment(),
  })

  useEffect(() => {
    onChangeRef.current = onChange
    onSelectFindingRef.current = onSelectFinding
  }, [onChange, onSelectFinding])

  useEffect(() => {
    if (!containerRef.current) {
      return undefined
    }
    const comp = compartmentsRef.current

    const severityGutter = gutter({
      class: 'cm-severity-gutter',
      lineMarker(view, line) {
        const lineNum = view.state.doc.lineAt(line.from).number
        const stateMarkers = view.state.field(markersField).gutterMarkers
        const info = stateMarkers.get(lineNum)
        return info ? new SeverityGutterMarker(info) : null
      },
      domEventHandlers: {
        click(view, line) {
          const lineNum = view.state.doc.lineAt(line.from).number
          const stateMarkers = view.state.field(markersField).gutterMarkers
          const info = stateMarkers.get(lineNum)
          if (info?.topFinding && onSelectFindingRef.current) {
            onSelectFindingRef.current(info.topFinding)
            return true
          }
          return false
        },
      },
    })

    const initial = initialPropsRef.current
    const state = EditorState.create({
      doc: initial.code || '',
      extensions: [
        severityGutter,
        comp.lineNumbers.of(lineNumbers({ formatNumber: (number) => number + initial.lineNumberStart - 1 })),
        history(),
        keymap.of([...defaultKeymap, ...historyKeymap]),
        syntaxHighlighting(defaultHighlightStyle, { fallback: true }),
        markersField,
        highlightField,
        comp.lang.of(getLanguageExtension(initial.language, initial.mode)),
        comp.theme.of(createEditorTheme(initial.theme, initial.fontSize, initial.wrapLines)),
        comp.whitespace.of(initial.showWhitespace ? highlightWhitespace() : []),
        comp.readOnly.of([
          EditorState.readOnly.of(Boolean(initial.disabled)),
          EditorView.editable.of(!initial.disabled),
        ]),
        comp.attrs.of(
          EditorView.contentAttributes.of({
            id: 'code-editor',
            role: 'textbox',
            'aria-labelledby': 'code-editor-label',
            'aria-label': initial.ariaLabel,
            'aria-multiline': 'true',
            'aria-readonly': initial.disabled ? 'true' : 'false',
            'data-disabled': initial.disabled ? 'true' : 'false',
          }),
        ),
        comp.placeholder.of(
          initial.placeholder ? cmPlaceholder(initial.placeholder) : [],
        ),
        EditorView.updateListener.of((update) => {
          if (update.docChanged && !applyingExternalRef.current) {
            onChangeRef.current?.(update.state.doc.toString())
          }
        }),
      ],
    })

    const view = new EditorView({
      state,
      parent: containerRef.current,
    })
    view.contentDOM.__cmView = view
    viewRef.current = view

    return () => {
      if (view.contentDOM) {
        delete view.contentDOM.__cmView
      }
      view.destroy()
      viewRef.current = null
    }
  }, [])

  // Sync external code changes (e.g. sample load or clear)
  useEffect(() => {
    const view = viewRef.current
    if (!view) {
      return
    }
    const current = view.state.doc.toString()
    if (current !== code) {
      applyingExternalRef.current = true
      view.dispatch({
        changes: { from: 0, to: current.length, insert: code || '' },
      })
      applyingExternalRef.current = false
    }
  }, [code])

  // Sync language / mode / theme / disabled / ariaLabel / placeholder
  useEffect(() => {
    const view = viewRef.current
    if (!view) {
      return
    }
    const comp = compartmentsRef.current
    view.dispatch({
      effects: [
        comp.lang.reconfigure(getLanguageExtension(language, mode)),
        comp.theme.reconfigure(createEditorTheme(theme, fontSize, wrapLines)),
        comp.whitespace.reconfigure(showWhitespace ? highlightWhitespace() : []),
        comp.readOnly.reconfigure([
          EditorState.readOnly.of(Boolean(disabled)),
          EditorView.editable.of(!disabled),
        ]),
        comp.attrs.reconfigure(
          EditorView.contentAttributes.of({
            id: 'code-editor',
            role: 'textbox',
            'aria-labelledby': 'code-editor-label',
            'aria-label': ariaLabel,
            'aria-multiline': 'true',
            'aria-readonly': disabled ? 'true' : 'false',
            'data-disabled': disabled ? 'true' : 'false',
          }),
        ),
        comp.placeholder.reconfigure(placeholder ? cmPlaceholder(placeholder) : []),
      ],
    })
  }, [language, mode, theme, disabled, ariaLabel, placeholder, wrapLines, showWhitespace, fontSize])

  useEffect(() => {
    const view = viewRef.current
    if (!view) return
    view.dispatch({ effects: compartmentsRef.current.lineNumbers.reconfigure(
      lineNumbers({ formatNumber: (number) => number + lineNumberStart - 1 }),
    ) })
  }, [lineNumberStart])

  // Sync severity markers
  useEffect(() => {
    const view = viewRef.current
    if (!view) {
      return
    }
    const mapped = mapFindingsToMarkers(findings, view.state.doc.lines)
    view.dispatch({
      effects: setMarkersEffect.of(mapped),
    })
  }, [findings, code])

  // Sync highlighted line range & scroll into view
  useEffect(() => {
    const view = viewRef.current
    if (!view) {
      return
    }
    const effects = [setHighlightEffect.of(highlightedRange)]
    if (highlightedRange?.start) {
      const targetLine = Math.max(
        1,
        Math.min(highlightedRange.start, view.state.doc.lines),
      )
      const lineObj = view.state.doc.line(targetLine)
      effects.push(EditorView.scrollIntoView(lineObj.from, { y: 'center' }))
    }
    view.dispatch({ effects })
  }, [highlightedRange])

  const rangeAttr = highlightedRange?.start
    ? `${highlightedRange.start + lineNumberStart - 1}-${(highlightedRange.end || highlightedRange.start) + lineNumberStart - 1}`
    : undefined

  return (
    <div
      ref={containerRef}
      className="codemirror-host"
      data-highlighted-range={rangeAttr}
    />
  )
}
