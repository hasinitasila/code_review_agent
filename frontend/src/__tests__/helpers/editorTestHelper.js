import { act, screen, waitFor } from '@testing-library/react'

export function getEditorElement(label = 'Source code') {
  return screen.getByLabelText(label)
}

export async function waitForCodeMirrorReady(label = 'Source code') {
  await waitFor(
    () => {
      const cmEditor = document.querySelector('.cm-editor')
      if (!cmEditor) {
        throw new Error('CodeMirror .cm-editor element did not mount')
      }
      const el = screen.getByLabelText(label)
      if (!el.__cmView) {
        throw new Error('CodeMirror view instance not attached')
      }
    },
    { timeout: 8000 },
  )
  return screen.getByLabelText(label)
}

export function getEditorValue(label = 'Source code') {
  const el = screen.getByLabelText(label)
  if (!el.__cmView) {
    throw new Error('CodeMirror view instance missing on editor element')
  }
  return el.__cmView.state.doc.toString()
}

export function setEditorValue(value, label = 'Source code') {
  const el = screen.getByLabelText(label)
  if (!el.__cmView) {
    throw new Error('CodeMirror view instance missing on editor element')
  }
  act(() => {
    el.__cmView.dispatch({
      changes: { from: 0, to: el.__cmView.state.doc.length, insert: value },
    })
  })
}

export function isEditorDisabled(label = 'Source code') {
  const cmEditor = document.querySelector('.cm-editor')
  if (!cmEditor) {
    throw new Error('CodeMirror .cm-editor element is missing')
  }
  const el = screen.getByLabelText(label)
  return (
    el.getAttribute('contenteditable') === 'false' ||
    el.getAttribute('aria-readonly') === 'true'
  )
}
