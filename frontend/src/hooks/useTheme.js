import { useCallback, useEffect, useState } from 'react'
import {
  applyTheme,
  readStoredTheme,
  resolveInitialTheme,
  writeStoredTheme,
} from '../lib/theme'

export function useTheme() {
  const [theme, setTheme] = useState(() => resolveInitialTheme())

  useEffect(() => {
    applyTheme(theme)
  }, [theme])

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') {
      return undefined
    }
    const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)')
    function handleChange(event) {
      if (readStoredTheme() === null) {
        const next = event.matches ? 'dark' : 'light'
        setTheme(next)
      }
    }
    if (typeof mediaQuery.addEventListener === 'function') {
      mediaQuery.addEventListener('change', handleChange)
      return () => mediaQuery.removeEventListener('change', handleChange)
    }
    return undefined
  }, [])

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === 'dark' ? 'light' : 'dark'
      writeStoredTheme(next)
      applyTheme(next)
      return next
    })
  }, [])

  return { theme, toggleTheme }
}
