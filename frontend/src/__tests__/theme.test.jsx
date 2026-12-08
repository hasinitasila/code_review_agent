import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import {
  readStoredTheme,
  resolveInitialTheme,
  THEME_STORAGE_KEY,
  writeStoredTheme,
} from '../lib/theme'

function stubMatchMedia(matches) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn().mockImplementation((query) => ({
      matches,
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  )
}

function stubHealthFetch() {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url) => {
      const target = String(url)
      if (target.endsWith('/health')) {
        return { ok: true, json: async () => ({ status: 'ok' }) }
      }
      if (target.endsWith('/config/status')) {
        return {
          ok: true,
          json: async () => ({
            provider: 'mock',
            model: 'mock-reviewer-v1',
            mock_mode: true,
            max_code_chars: 20000,
          }),
        }
      }
      if (target.endsWith('/samples')) {
        return { ok: true, json: async () => [] }
      }
      return { ok: false, status: 404, json: async () => ({}) }
    }),
  )
}

describe('theme utilities and header toggle', () => {
  beforeEach(() => {
    window.localStorage.clear()
    document.documentElement.removeAttribute('data-theme')
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    window.localStorage.clear()
    document.documentElement.removeAttribute('data-theme')
  })

  it('respects prefers-color-scheme when no stored preference exists', () => {
    stubMatchMedia(true)
    expect(resolveInitialTheme()).toBe('dark')

    stubMatchMedia(false)
    expect(resolveInitialTheme()).toBe('light')
  })

  it('handles localStorage errors gracefully', () => {
    const getSpy = vi
      .spyOn(Storage.prototype, 'getItem')
      .mockImplementation(() => {
        throw new Error('SecurityError')
      })
    const setSpy = vi
      .spyOn(Storage.prototype, 'setItem')
      .mockImplementation(() => {
        throw new Error('QuotaExceededError')
      })

    expect(readStoredTheme()).toBeNull()
    expect(() => writeStoredTheme('dark')).not.toThrow()

    getSpy.mockRestore()
    setSpy.mockRestore()
  })

  it('toggles theme in Header, updates data-theme, and persists to localStorage', async () => {
    stubMatchMedia(false)
    stubHealthFetch()

    render(<App />)
    await screen.findByText('Backend connected')

    expect(document.documentElement.getAttribute('data-theme')).toBe('light')

    const toggleBtn = screen.getByRole('button', {
      name: 'Switch to dark theme',
    })
    fireEvent.click(toggleBtn)

    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')

    const lightBtn = screen.getByRole('button', {
      name: 'Switch to light theme',
    })
    fireEvent.click(lightBtn)

    expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('light')

    // Help button in header toggles pipeline steps
    const helpBtn = screen.getByRole('button', { name: 'Toggle pipeline help' })
    fireEvent.click(helpBtn)
    expect(screen.getByText('1. Prepare')).toBeInTheDocument()
  })
})
