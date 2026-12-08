import { useCallback, useState } from 'react'

export const LAYOUT_STORAGE_KEY = 'codereview_layout'
export const MIN_SPLIT_PERCENT = 30
export const MAX_SPLIT_PERCENT = 70
export const DEFAULT_SPLIT_PERCENT = 48

export function clampSplitPercent(value) {
  const num = Number(value)
  if (!Number.isFinite(num)) {
    return DEFAULT_SPLIT_PERCENT
  }
  return Math.min(MAX_SPLIT_PERCENT, Math.max(MIN_SPLIT_PERCENT, Math.round(num)))
}

export function readLayoutPreferences() {
  try {
    const raw = window.localStorage.getItem(LAYOUT_STORAGE_KEY)
    if (!raw) {
      return { splitPercent: DEFAULT_SPLIT_PERCENT, traceCollapsed: false }
    }
    const parsed = JSON.parse(raw)
    return {
      splitPercent: clampSplitPercent(parsed?.splitPercent),
      traceCollapsed: Boolean(parsed?.traceCollapsed),
    }
  } catch {
    return { splitPercent: DEFAULT_SPLIT_PERCENT, traceCollapsed: false }
  }
}

export function writeLayoutPreferences(prefs) {
  try {
    window.localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(prefs))
  } catch {
    // Ignore storage write errors in restricted contexts
  }
}

export function useLayoutPreferences() {
  const [layout, setLayout] = useState(() => readLayoutPreferences())

  const setSplitPercent = useCallback((nextValue) => {
    setLayout((prev) => {
      const resolved =
        typeof nextValue === 'function' ? nextValue(prev.splitPercent) : nextValue
      const next = {
        ...prev,
        splitPercent: clampSplitPercent(resolved),
      }
      writeLayoutPreferences(next)
      return next
    })
  }, [])

  const toggleTraceCollapsed = useCallback(() => {
    setLayout((prev) => {
      const next = {
        ...prev,
        traceCollapsed: !prev.traceCollapsed,
      }
      writeLayoutPreferences(next)
      return next
    })
  }, [])

  return {
    splitPercent: layout.splitPercent,
    traceCollapsed: layout.traceCollapsed,
    setSplitPercent,
    toggleTraceCollapsed,
  }
}
