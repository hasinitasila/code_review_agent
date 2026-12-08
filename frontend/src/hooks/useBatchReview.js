import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { batchReducer, initialBatchState } from '../lib/batchReducer'
import { startBatchStream } from '../lib/batchStream'
import { parseCooldownSeconds } from '../lib/reviewHelpers'
import { StreamHttpError } from '../lib/reviewStream'

export function useBatchReview(apiBaseUrl = '') {
  const [batchState, dispatch] = useReducer(batchReducer, initialBatchState)
  const [runError, setRunError] = useState('')
  const [canRetry, setCanRetry] = useState(false)
  const [cooldownSeconds, setCooldownSeconds] = useState(0)
  const [elapsedMs, setElapsedMs] = useState(0)
  const [idleSeconds, setIdleSeconds] = useState(0)

  const abortControllerRef = useRef(null)
  const startedAtRef = useRef(null)
  const lastActivityRef = useRef(null)

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort()
    }
  }, [])

  useEffect(() => {
    if (batchState.status !== 'running') {
      return undefined
    }
    const timer = setInterval(() => {
      const now = Date.now()
      if (startedAtRef.current !== null) {
        setElapsedMs(now - startedAtRef.current)
      }
      if (lastActivityRef.current !== null) {
        setIdleSeconds(Math.floor((now - lastActivityRef.current) / 1000))
      }
    }, 250)
    return () => clearInterval(timer)
  }, [batchState.status])

  useEffect(() => {
    if (cooldownSeconds <= 0) {
      return undefined
    }
    const timer = setTimeout(() => {
      setCooldownSeconds((prev) => Math.max(0, prev - 1))
    }, 1000)
    return () => clearTimeout(timer)
  }, [cooldownSeconds])

  const startBatchReview = useCallback(
    async (files) => {
      if (batchState.status === 'running' || !Array.isArray(files) || files.length === 0) {
        return
      }
      const controller = new AbortController()
      abortControllerRef.current = controller
      const now = Date.now()
      startedAtRef.current = now
      lastActivityRef.current = now
      setElapsedMs(0)
      setIdleSeconds(0)
      setRunError('')
      setCanRetry(false)

      dispatch({ type: 'BATCH_START', files })

      let receivedAny = false
      try {
        await startBatchStream({
          apiBaseUrl,
          files: files.map((f) => ({
            path: f.path,
            content: f.content,
            language: f.language,
            mode: f.mode,
          })),
          signal: controller.signal,
          onActivity: () => {
            lastActivityRef.current = Date.now()
            setIdleSeconds(0)
          },
          onEvent: (evt) => {
            receivedAny = true
            dispatch({ type: evt.event, payload: evt.data })
          },
        })
        if (startedAtRef.current !== null) {
          setElapsedMs(Date.now() - startedAtRef.current)
        }
      } catch (err) {
        if (err?.name === 'AbortError' || controller.signal.aborted) {
          dispatch({ type: 'BATCH_CANCEL' })
        } else if (err instanceof StreamHttpError) {
          if (!receivedAny) {
            dispatch({ type: 'BATCH_RESET' })
          }
          if (err.status === 429) {
            const waitSecs = parseCooldownSeconds(err.message)
            setCooldownSeconds(waitSecs)
            setRunError(`${err.message} You can run again in ${waitSecs}s.`)
          } else {
            setRunError(err.message)
          }
        } else {
          const message = err?.message || 'Network error during batch review.'
          setCanRetry(true)
          if (receivedAny) {
            dispatch({ type: 'BATCH_CONNECTION_ERROR', message })
          } else {
            dispatch({ type: 'BATCH_RESET' })
            setRunError(message)
          }
        }
      } finally {
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null
        }
      }
    },
    [apiBaseUrl, batchState.status],
  )

  const stopBatchReview = useCallback(() => {
    abortControllerRef.current?.abort()
  }, [])

  const resetBatch = useCallback(() => {
    setRunError('')
    setCanRetry(false)
    setElapsedMs(0)
    setIdleSeconds(0)
    dispatch({ type: 'BATCH_RESET' })
  }, [])

  const selectBatchFile = useCallback((index) => {
    dispatch({ type: 'BATCH_SELECT_FILE', index })
  }, [])

  return {
    batchState,
    elapsedMs,
    idleSeconds,
    runError,
    canRetry,
    cooldownSeconds,
    startBatchReview,
    stopBatchReview,
    resetBatch,
    selectBatchFile,
  }
}
