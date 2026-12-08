import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { parseCooldownSeconds } from '../lib/reviewHelpers'
import { initialReviewState, reviewReducer } from '../lib/reviewReducer'
import { startReviewStream, StreamHttpError } from '../lib/reviewStream'

export function useLiveReview(apiBaseUrl = '', { onStreamSuccess } = {}) {
  const [reviewState, dispatch] = useReducer(reviewReducer, initialReviewState)
  const [runError, setRunError] = useState('')
  const [canRetry, setCanRetry] = useState(false)
  const [cooldownSeconds, setCooldownSeconds] = useState(0)

  const [elapsedMs, setElapsedMs] = useState(0)
  const [idleSeconds, setIdleSeconds] = useState(0)
  const [runSeq, setRunSeq] = useState(0)

  const abortControllerRef = useRef(null)
  const startedAtRef = useRef(null)
  const lastActivityRef = useRef(null)

  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort()
      }
    }
  }, [])

  // Live elapsed timer & stale-activity tracker while running
  useEffect(() => {
    if (reviewState.status !== 'running') {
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
  }, [reviewState.status])

  // 429 cooldown countdown timer
  useEffect(() => {
    if (cooldownSeconds <= 0) {
      return undefined
    }
    const timer = setTimeout(() => {
      setCooldownSeconds((prev) => Math.max(0, prev - 1))
    }, 1000)
    return () => clearTimeout(timer)
  }, [cooldownSeconds])

  const beginActivityTracking = useCallback(() => {
    const now = Date.now()
    startedAtRef.current = now
    lastActivityRef.current = now
    setElapsedMs(0)
    setIdleSeconds(0)
    setRunError('')
    setCanRetry(false)
    setRunSeq((n) => n + 1)
  }, [])

  const touchActivity = useCallback(() => {
    lastActivityRef.current = Date.now()
    setIdleSeconds(0)
  }, [])

  const clearRunError = useCallback(() => {
    setRunError('')
    setCanRetry(false)
  }, [])

  const resetReview = useCallback(() => {
    setRunError('')
    setCanRetry(false)
    setElapsedMs(0)
    setIdleSeconds(0)
    dispatch({ type: 'RESET' })
  }, [])

  const startLiveReview = useCallback(
    async ({ code, filename, language, mode }) => {
      if (reviewState.status === 'running') {
        return
      }

      const controller = new AbortController()
      abortControllerRef.current = controller
      beginActivityTracking()
      dispatch({ type: 'LIVE_START', sourceLabel: 'Live stream' })

      let receivedAnyEvent = false

      try {
        await startReviewStream({
          apiBaseUrl,
          request: {
            code,
            filename: filename.trim() || 'snippet.py',
            language,
            mode,
          },
          signal: controller.signal,
          onActivity: touchActivity,
          onEvent: (evt) => {
            receivedAnyEvent = true
            dispatch({ type: evt.event, payload: evt.data })
          },
        })
        if (startedAtRef.current !== null) {
          setElapsedMs(Date.now() - startedAtRef.current)
        }
        onStreamSuccess?.()
      } catch (err) {
        if (err?.name === 'AbortError' || controller.signal.aborted) {
          dispatch({ type: 'CANCEL_REVIEW' })
        } else if (err instanceof StreamHttpError) {
          if (!receivedAnyEvent) {
            dispatch({ type: 'RESET' })
          }
          if (err.status === 429) {
            const waitSecs = parseCooldownSeconds(err.message)
            setCooldownSeconds(waitSecs)
            setRunError(`${err.message} You can run again in ${waitSecs}s.`)
          } else {
            setRunError(err.message)
          }
        } else {
          const message =
            err?.message ||
            'Network error or backend unreachable while running the review.'
          setCanRetry(true)
          if (receivedAnyEvent) {
            dispatch({ type: 'CONNECTION_ERROR', message })
          } else {
            dispatch({ type: 'RESET' })
            setRunError(
              `Could not connect to the backend (${message}). Check that the server is running and retry.`,
            )
          }
        }
      } finally {
        if (abortControllerRef.current === controller) {
          abortControllerRef.current = null
        }
      }
    },
    [apiBaseUrl, beginActivityTracking, onStreamSuccess, reviewState.status, touchActivity],
  )

  const stopLiveReview = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort()
    }
  }, [])

  return {
    reviewState,
    dispatch,
    elapsedMs,
    idleSeconds,
    runSeq,
    runError,
    canRetry,
    cooldownSeconds,
    startLiveReview,
    stopLiveReview,
    resetReview,
    clearRunError,
    beginActivityTracking,
    touchActivity,
  }
}
