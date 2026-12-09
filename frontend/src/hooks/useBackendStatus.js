import { useCallback, useEffect, useState } from 'react'

const DEFAULT_MAX_CODE_CHARS = 20000
const RETRY_INTERVAL_MS = 5000

export function useBackendStatus(apiBaseUrl = '') {
  const [backendStatus, setBackendStatus] = useState('checking')
  const [llmMode, setLlmMode] = useState(null)
  const [modelName, setModelName] = useState('')
  const [keyConfigured, setKeyConfigured] = useState(false)
  const [maxCodeChars, setMaxCodeChars] = useState(DEFAULT_MAX_CODE_CHARS)
  const [batchLimits, setBatchLimits] = useState({
    maxFilesPerBatch: 10,
    maxZipBytes: 2_000_000,
    maxLlmCallsPerBatch: 40,
    githubFetchEnabled: true,
  })

  const checkBackendStatus = useCallback(async () => {
    try {
      const healthRes = await fetch(`${apiBaseUrl}/health`)
      if (!healthRes.ok) {
        throw new Error(`HTTP ${healthRes.status}`)
      }
      const healthData = await healthRes.json()
      const isConnected = healthData?.status === 'ok'
      setBackendStatus(isConnected ? 'connected' : 'disconnected')

      if (isConnected) {
        const configRes = await fetch(`${apiBaseUrl}/config/status`)
        if (configRes.ok) {
          const cfg = await configRes.json()
          setLlmMode(cfg.mock_mode ? 'mock' : 'live')
          setModelName(cfg.model || '')
          setKeyConfigured(Boolean(cfg.key_configured))
          if (typeof cfg.max_code_chars === 'number') {
            setMaxCodeChars(cfg.max_code_chars)
          }
          setBatchLimits({
            maxFilesPerBatch: cfg.max_files_per_batch ?? 10,
            maxZipBytes: cfg.max_zip_bytes ?? 2_000_000,
            maxLlmCallsPerBatch: cfg.max_llm_calls_per_batch ?? 40,
            githubFetchEnabled: cfg.github_fetch_enabled !== false,
          })
        }
      } else {
        setLlmMode(null)
      }
      return isConnected
    } catch {
      setBackendStatus('disconnected')
      setLlmMode(null)
      return false
    }
  }, [apiBaseUrl])

  useEffect(() => {
    let active = true

    async function runInitialCheck() {
      const ok = await checkBackendStatus()
      if (!active) {
        return
      }
      void ok
    }

    runInitialCheck()
    return () => {
      active = false
    }
  }, [checkBackendStatus])

  useEffect(() => {
    if (backendStatus !== 'disconnected') {
      return undefined
    }
    const timer = setInterval(() => {
      void checkBackendStatus()
    }, RETRY_INTERVAL_MS)
    return () => clearInterval(timer)
  }, [backendStatus, checkBackendStatus])

  return {
    backendStatus,
    llmMode,
    modelName,
    keyConfigured,
    maxCodeChars,
    batchLimits,
    refreshBackendStatus: checkBackendStatus,
  }
}
