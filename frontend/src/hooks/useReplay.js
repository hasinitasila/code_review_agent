import { useCallback, useEffect, useRef, useState } from 'react'
import { AVAILABLE_FIXTURES } from '../fixtures'
import { computeReplayDelayMs } from '../lib/reviewHelpers'
import { parseSseText } from '../lib/sseParser'

export function useReplay({
  dispatch,
  isRunning,
  onBeforeStart,
  onEventDispatched,
}) {
  const [selectedFixtureId, setSelectedFixtureId] = useState(
    AVAILABLE_FIXTURES[0]?.id || '',
  )
  const [replaySpeed, setReplaySpeed] = useState(1)
  const replayTimerRef = useRef(null)

  const stopReplay = useCallback(() => {
    if (replayTimerRef.current !== null) {
      clearTimeout(replayTimerRef.current)
      replayTimerRef.current = null
    }
  }, [])

  useEffect(() => stopReplay, [stopReplay])

  const startReplay = useCallback(() => {
    if (isRunning) {
      return
    }
    const fixture = AVAILABLE_FIXTURES.find((f) => f.id === selectedFixtureId)
    if (!fixture) {
      return
    }

    stopReplay()
    onBeforeStart?.()

    const parsedEvents = parseSseText(fixture.rawText)
    dispatch({
      type: 'REPLAY_START',
      sourceLabel: 'Replay (recorded)',
    })

    let idx = 0
    function stepNext() {
      if (idx >= parsedEvents.length) {
        replayTimerRef.current = null
        return
      }
      const evt = parsedEvents[idx]
      idx += 1
      onEventDispatched?.()
      dispatch({ type: evt.event, payload: evt.data })
      if (idx >= parsedEvents.length) {
        replayTimerRef.current = null
        return
      }
      const nextEvt = parsedEvents[idx]
      const delayMs = computeReplayDelayMs(evt, nextEvt, replaySpeed)
      replayTimerRef.current = setTimeout(stepNext, delayMs)
    }

    replayTimerRef.current = setTimeout(stepNext, 30)
  }, [
    dispatch,
    isRunning,
    onBeforeStart,
    onEventDispatched,
    replaySpeed,
    selectedFixtureId,
    stopReplay,
  ])

  return {
    selectedFixtureId,
    setSelectedFixtureId,
    replaySpeed,
    setReplaySpeed,
    startReplay,
    stopReplay,
  }
}
