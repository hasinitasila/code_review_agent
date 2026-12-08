import { useCallback, useState } from 'react'

const PAGE_SIZE = 15

export function useReviewHistory(apiBaseUrl = '') {
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [storeCode, setStoreCode] = useState(true)
  const [settingsSaving, setSettingsSaving] = useState(false)

  const fetchReviews = useCallback(
    async ({ q = '', degraded = false, language = '', offset = 0, append = false } = {}) => {
      setLoading(true)
      setError('')
      try {
        const params = new URLSearchParams()
        params.set('limit', String(PAGE_SIZE))
        params.set('offset', String(offset))
        if (q.trim()) {
          params.set('q', q.trim())
        }
        if (degraded) {
          params.set('degraded', 'true')
        }
        if (language) {
          params.set('language', language)
        }
        const res = await fetch(`${apiBaseUrl}/reviews?${params.toString()}`)
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`)
        }
        const data = await res.json()
        const nextItems = Array.isArray(data.items) ? data.items : []
        setTotal(typeof data.total === 'number' ? data.total : nextItems.length)
        setItems((prev) => (append ? [...prev, ...nextItems] : nextItems))
      } catch {
        setError('Could not load review history from the backend.')
      } finally {
        setLoading(false)
      }
    },
    [apiBaseUrl],
  )

  const fetchSettings = useCallback(async () => {
    try {
      const res = await fetch(`${apiBaseUrl}/settings/history`)
      if (res.ok) {
        const data = await res.json()
        setStoreCode(data.store_code !== false)
      }
    } catch {
      // Keep default storeCode on transient fetch error
    }
  }, [apiBaseUrl])

  const updateStoreCode = useCallback(
    async (nextStoreCode) => {
      setSettingsSaving(true)
      setError('')
      try {
        const res = await fetch(`${apiBaseUrl}/settings/history`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ store_code: Boolean(nextStoreCode) }),
        })
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`)
        }
        const data = await res.json()
        setStoreCode(Boolean(data.store_code))
      } catch {
        setError('Could not update privacy setting.')
      } finally {
        setSettingsSaving(false)
      }
    },
    [apiBaseUrl],
  )

  const loadReviewDetail = useCallback(
    async (reviewId) => {
      const res = await fetch(
        `${apiBaseUrl}/reviews/${encodeURIComponent(reviewId)}`,
      )
      if (!res.ok) {
        throw new Error(`Failed to load review (${res.status})`)
      }
      return await res.json()
    },
    [apiBaseUrl],
  )

  const deleteReview = useCallback(
    async (reviewId) => {
      setError('')
      try {
        const res = await fetch(
          `${apiBaseUrl}/reviews/${encodeURIComponent(reviewId)}`,
          { method: 'DELETE' },
        )
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`)
        }
        setItems((prev) => prev.filter((item) => item.id !== reviewId))
        setTotal((prev) => Math.max(0, prev - 1))
        return true
      } catch {
        setError('Could not delete the selected review.')
        return false
      }
    },
    [apiBaseUrl],
  )

  const deleteAllReviews = useCallback(async () => {
    setError('')
    try {
      const res = await fetch(`${apiBaseUrl}/reviews?confirm=true`, {
        method: 'DELETE',
      })
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`)
      }
      setItems([])
      setTotal(0)
      return true
    } catch {
      setError('Could not clear review history.')
      return false
    }
  }, [apiBaseUrl])

  return {
    items,
    total,
    loading,
    error,
    storeCode,
    settingsSaving,
    fetchReviews,
    fetchSettings,
    updateStoreCode,
    loadReviewDetail,
    deleteReview,
    deleteAllReviews,
  }
}
