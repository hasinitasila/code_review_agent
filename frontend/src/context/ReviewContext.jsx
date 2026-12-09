import { useCallback, useEffect, useRef, useState } from 'react'
import { ReviewContext } from './useReviewContext'
import { useBackendStatus } from '../hooks/useBackendStatus'
import { useBatchReview } from '../hooks/useBatchReview'
import {
  MAX_SPLIT_PERCENT,
  MIN_SPLIT_PERCENT,
  useLayoutPreferences,
} from '../hooks/useLayoutPreferences'
import { useLiveReview } from '../hooks/useLiveReview'
import { useReplay } from '../hooks/useReplay'
import { useReviewHistory } from '../hooks/useReviewHistory'
import { useSamples } from '../hooks/useSamples'
import { useTheme } from '../hooks/useTheme'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

export function ReviewProvider({ children }) {
  const { theme, toggleTheme } = useTheme()
  const {
    splitPercent,
    traceCollapsed,
    setSplitPercent,
    toggleTraceCollapsed,
  } = useLayoutPreferences()

  const workspaceRef = useRef(null)
  const [savedViewInfo, setSavedViewInfo] = useState(null)

  const history = useReviewHistory(API_BASE_URL)
  const { loadReviewDetail } = history

  const {
    backendStatus,
    llmMode,
    modelName,
    keyConfigured,
    maxCodeChars,
    batchLimits,
    refreshBackendStatus,
  } = useBackendStatus(API_BASE_URL)

  const {
    samples,
    samplesLoading,
    samplesError,
    selectedSampleId,
    sampleContentLoading,
    selectSample,
    clearSelectedSample,
  } = useSamples({ apiBaseUrl: API_BASE_URL, backendStatus })

  const {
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
  } = useLiveReview(API_BASE_URL, { onStreamSuccess: refreshBackendStatus })

  const {
    batchState,
    elapsedMs: batchElapsedMs,
    idleSeconds: batchIdleSeconds,
    runError: batchRunError,
    canRetry: batchCanRetry,
    cooldownSeconds: batchCooldownSeconds,
    startBatchReview,
    stopBatchReview,
    resetBatch,
    selectBatchFile,
  } = useBatchReview(API_BASE_URL, { onStreamSuccess: refreshBackendStatus })

  const [sourceMode, setSourceMode] = useState('single')
  const lastBatchPayloadRef = useRef(null)
  const [code, setCode] = useState('')
  const [filename, setFilename] = useState('snippet.py')
  const [language, setLanguage] = useState('python')
  const [mode, setMode] = useState('code')
  const [highlightedRange, setHighlightedRange] = useState(null)
  const [selectedFindingId, setSelectedFindingId] = useState(null)
  const [activeTab, setActiveTab] = useState('trace')
  const [batchEstimate, setBatchEstimate] = useState(null)
  const prevStatusRef = useRef(reviewState.status)

  useEffect(() => {
    if (prevStatusRef.current !== 'done' && reviewState.status === 'done') {
      setActiveTab('findings')
    }
    prevStatusRef.current = reviewState.status
  }, [reviewState.status])

  const isRunning = reviewState.status === 'running'
  const isBatchRunning = batchState.status === 'running'
  const anyRunning = isRunning || isBatchRunning
  const hasActiveRun =
    reviewState.status !== 'idle' || batchState.status !== 'idle'

  const handleBeforeReplayStart = useCallback(() => {
    setHighlightedRange(null)
    setSelectedFindingId(null)
    setActiveTab('trace')
    beginActivityTracking()
  }, [beginActivityTracking])

  const {
    selectedFixtureId,
    setSelectedFixtureId,
    replaySpeed,
    setReplaySpeed,
    startReplay,
    stopReplay,
  } = useReplay({
    dispatch,
    isRunning,
    onBeforeStart: handleBeforeReplayStart,
    onEventDispatched: touchActivity,
  })

  const handleSelectSample = useCallback(
    async (sampleId) => {
      setHighlightedRange(null)
      setSelectedFindingId(null)
      clearRunError()
      const detail = await selectSample(sampleId)
      if (detail) {
        setCode(detail.content || '')
        setFilename(detail.filename || 'snippet.py')
        setLanguage(detail.language || 'python')
        setMode(detail.mode === 'diff' ? 'diff' : 'code')
      }
    },
    [clearRunError, selectSample],
  )

  const handleClear = useCallback(() => {
    if (isRunning) {
      return
    }
    stopReplay()
    clearSelectedSample()
    setCode('')
    setFilename('snippet.py')
    setLanguage('python')
    setMode('code')
    setHighlightedRange(null)
    setSelectedFindingId(null)
    setActiveTab('trace')
    resetReview()
  }, [clearSelectedSample, isRunning, resetReview, stopReplay])

  const handleStartNewReview = useCallback(() => {
    if (anyRunning) return
    handleClear()
    resetBatch()
    lastBatchPayloadRef.current = null
    setBatchEstimate(null)
    setSourceMode('single')
    setSavedViewInfo(null)
  }, [anyRunning, handleClear, resetBatch])

  const handleRunReview = useCallback(() => {
    if (isRunning) {
      return
    }
    stopReplay()
    setSavedViewInfo(null)
    setHighlightedRange(null)
    setSelectedFindingId(null)
    setActiveTab('trace')
    startLiveReview({ code, filename, language, mode })
  }, [code, filename, isRunning, language, mode, startLiveReview, stopReplay])

  const handleOpenSavedReview = useCallback(
    async (reviewId) => {
      const detail = await loadReviewDetail(reviewId)
      stopReplay()
      setHighlightedRange(null)
      setSelectedFindingId(null)
      setFilename(detail.filename || 'snippet.py')
      setLanguage(detail.language || 'python')
      setMode(detail.mode === 'diff' ? 'diff' : 'code')
      setCode(detail.stored_code && detail.code ? detail.code : '')
      setSavedViewInfo({
        id: detail.id,
        createdAt: detail.created_at,
        storedCode: detail.stored_code,
      })
      dispatch({
        type: 'LOAD_SAVED',
        result: detail.result,
        trace: detail.trace || [],
        sourceLabel: 'Saved review',
      })
      setActiveTab('findings')
      return detail
    },
    [dispatch, loadReviewDetail, stopReplay],
  )

  const handleExitSavedView = useCallback(() => {
    setSavedViewInfo(null)
    resetReview()
  }, [resetReview])

  const handleJumpToLines = useCallback((lineStart, lineEnd) => {
    if (!lineStart) {
      return
    }
    setHighlightedRange({
      start: lineStart,
      end: lineEnd || lineStart,
    })
  }, [])

  const handleSelectFindingFromEditor = useCallback((finding) => {
    if (!finding) {
      return
    }
    setSelectedFindingId(finding.id || null)
    if (finding.line_start) {
      setHighlightedRange({
        start: finding.line_start,
        end: finding.line_end || finding.line_start,
      })
    }
    setActiveTab('findings')
  }, [])

  const handleResizerPointerDown = useCallback(
    (event) => {
      if (!workspaceRef.current) {
        return
      }
      event.preventDefault()
      const rect = workspaceRef.current.getBoundingClientRect()
      if (!rect.width) {
        return
      }

      function onMove(moveEvent) {
        const pct = ((moveEvent.clientX - rect.left) / rect.width) * 100
        setSplitPercent(pct)
      }

      function onUp() {
        window.removeEventListener('pointermove', onMove)
        window.removeEventListener('pointerup', onUp)
      }

      window.addEventListener('pointermove', onMove)
      window.addEventListener('pointerup', onUp)
    },
    [setSplitPercent],
  )

  const handleResizerKeyDown = useCallback(
    (event) => {
      if (event.key === 'ArrowLeft') {
        event.preventDefault()
        setSplitPercent((prev) => prev - 2)
      } else if (event.key === 'ArrowRight') {
        event.preventDefault()
        setSplitPercent((prev) => prev + 2)
      } else if (event.key === 'Home') {
        event.preventDefault()
        setSplitPercent(MIN_SPLIT_PERCENT)
      } else if (event.key === 'End') {
        event.preventDefault()
        setSplitPercent(MAX_SPLIT_PERCENT)
      }
    },
    [setSplitPercent],
  )

  const handleRunBatch = useCallback(
    (files) => {
      if (anyRunning) {
        return
      }
      stopReplay()
      setSavedViewInfo(null)
      setHighlightedRange(null)
      setSelectedFindingId(null)
      lastBatchPayloadRef.current = files
      startBatchReview(files)
    },
    [anyRunning, startBatchReview, stopReplay],
  )

  const handleRetryBatch = useCallback(() => {
    if (!lastBatchPayloadRef.current || anyRunning) {
      return
    }
    handleRunBatch(lastBatchPayloadRef.current)
  }, [anyRunning, handleRunBatch])

  const handleSourceModeChange = useCallback(
    (nextMode) => {
      if (anyRunning) {
        return
      }
      setSourceMode(nextMode)
      setHighlightedRange(null)
      setSelectedFindingId(null)
    },
    [anyRunning],
  )

  const value = {
    apiBaseUrl: API_BASE_URL,
    theme,
    toggleTheme,
    splitPercent,
    traceCollapsed,
    setSplitPercent,
    toggleTraceCollapsed,
    workspaceRef,
    savedViewInfo,
    setSavedViewInfo,
    history,
    backendStatus,
    llmMode,
    modelName,
    keyConfigured,
    maxCodeChars,
    batchLimits,
    batchEstimate,
    setBatchEstimate,
    samples,
    samplesLoading,
    samplesError,
    selectedSampleId,
    sampleContentLoading,
    reviewState,
    dispatch,
    elapsedMs,
    idleSeconds,
    runSeq,
    runError,
    canRetry,
    cooldownSeconds,
    stopLiveReview,
    clearRunError,
    batchState,
    batchElapsedMs,
    batchIdleSeconds,
    batchRunError,
    batchCanRetry,
    batchCooldownSeconds,
    stopBatchReview,
    resetBatch,
    selectBatchFile,
    sourceMode,
    code,
    setCode,
    filename,
    setFilename,
    language,
    setLanguage,
    mode,
    setMode,
    highlightedRange,
    setHighlightedRange,
    selectedFindingId,
    setSelectedFindingId,
    activeTab,
    setActiveTab,
    isRunning,
    isBatchRunning,
    anyRunning,
    hasActiveRun,
    selectedFixtureId,
    setSelectedFixtureId,
    replaySpeed,
    setReplaySpeed,
    startReplay,
    handleSelectSample,
    handleClear,
    handleStartNewReview,
    handleRunReview,
    handleOpenSavedReview,
    handleExitSavedView,
    handleJumpToLines,
    handleSelectFindingFromEditor,
    handleResizerPointerDown,
    handleResizerKeyDown,
    handleRunBatch,
    handleRetryBatch,
    handleSourceModeChange,
  }

  return (
    <ReviewContext.Provider value={value}>{children}</ReviewContext.Provider>
  )
}
