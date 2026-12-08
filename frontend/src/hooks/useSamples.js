import { useCallback, useEffect, useState } from 'react'

export function useSamples({ apiBaseUrl = '', backendStatus }) {
  const [samples, setSamples] = useState([])
  const [samplesLoading, setSamplesLoading] = useState(true)
  const [samplesError, setSamplesError] = useState(null)
  const [selectedSampleId, setSelectedSampleId] = useState('')
  const [sampleContentLoading, setSampleContentLoading] = useState(false)

  const loadSamples = useCallback(async () => {
    try {
      const res = await fetch(`${apiBaseUrl}/samples`)
      if (res.ok) {
        const list = await res.json()
        setSamples(Array.isArray(list) ? list : [])
        setSamplesError(null)
      } else {
        setSamplesError('Could not load demo samples from the backend.')
      }
    } catch {
      setSamplesError('Could not connect to backend to load samples.')
    } finally {
      setSamplesLoading(false)
    }
  }, [apiBaseUrl])

  useEffect(() => {
    let active = true

    async function fetchOnMountOrReconnect() {
      if (backendStatus === 'disconnected') {
        return
      }
      if (!active) {
        return
      }
      await loadSamples()
    }

    if (backendStatus === 'checking' || backendStatus === 'connected') {
      void fetchOnMountOrReconnect()
    }

    return () => {
      active = false
    }
  }, [backendStatus, loadSamples])

  const selectSample = useCallback(
    async (sampleId) => {
      setSelectedSampleId(sampleId)
      if (!sampleId) {
        return null
      }

      setSampleContentLoading(true)
      setSamplesError(null)
      try {
        const res = await fetch(
          `${apiBaseUrl}/samples/${encodeURIComponent(sampleId)}`,
        )
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`)
        }
        return await res.json()
      } catch {
        setSamplesError(`Failed to load sample "${sampleId}".`)
        return null
      } finally {
        setSampleContentLoading(false)
      }
    },
    [apiBaseUrl],
  )

  const clearSelectedSample = useCallback(() => {
    setSelectedSampleId('')
  }, [])

  const effectiveLoading =
    backendStatus === 'disconnected' ? false : samplesLoading
  const effectiveError =
    backendStatus === 'disconnected'
      ? samplesError || 'Backend is disconnected; demo samples unavailable.'
      : samplesError

  return {
    samples,
    samplesLoading: effectiveLoading,
    samplesError: effectiveError,
    selectedSampleId,
    sampleContentLoading,
    selectSample,
    clearSelectedSample,
  }
}
