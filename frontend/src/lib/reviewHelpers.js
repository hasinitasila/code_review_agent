const MAX_REPLAY_GAP_MS = 1500
const MIN_REPLAY_GAP_MS = 25

export function computeReplayDelayMs(prevEvt, nextEvt, speedMultiplier) {
  const prevRaw = prevEvt?.data?.timestamp
  const nextRaw = nextEvt?.data?.timestamp
  let gap = 90
  if (prevRaw && nextRaw) {
    const prevMs = Date.parse(prevRaw)
    const nextMs = Date.parse(nextRaw)
    if (!Number.isNaN(prevMs) && !Number.isNaN(nextMs)) {
      gap = Math.min(Math.max(nextMs - prevMs, MIN_REPLAY_GAP_MS), MAX_REPLAY_GAP_MS)
    }
  }
  const speed = speedMultiplier === 2 ? 2 : 1
  return Math.max(15, Math.round(gap / speed))
}

export function parseCooldownSeconds(detail) {
  const match = String(detail || '').match(/(\d+(?:\.\d+)?)\s*s/i)
  if (match) {
    return Math.max(1, Math.ceil(Number(match[1])))
  }
  return 3
}

export function formatElapsed(ms) {
  if (typeof ms !== 'number' || ms < 0) {
    return '0.0s'
  }
  return `${(ms / 1000).toFixed(1)}s`
}
