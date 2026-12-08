export const AGENT_GROUPS = [
  { key: 'orchestrator', label: 'Orchestrator' },
  { key: 'planner', label: 'Planner' },
  { key: 'bug', label: 'Bug Specialist' },
  { key: 'security', label: 'Security Specialist' },
  { key: 'performance', label: 'Performance Specialist' },
  { key: 'style', label: 'Style Specialist' },
  { key: 'verifier', label: 'Verifier' },
]

export const ALLOWED_PLAN_TARGETS = new Set([
  'bug',
  'security',
  'performance',
  'style',
])

export function normalizeAgentKey(agentName) {
  if (!agentName) {
    return 'orchestrator'
  }
  if (agentName.endsWith('_specialist')) {
    return agentName.replace(/_specialist$/, '')
  }
  if (agentName === 'validator') {
    return 'verifier'
  }
  return AGENT_GROUPS.some((g) => g.key === agentName)
    ? agentName
    : 'orchestrator'
}

function createInitialAgents() {
  const map = {}
  for (const group of AGENT_GROUPS) {
    map[group.key] = {
      key: group.key,
      label: group.label,
      status: 'waiting',
      durationMs: null,
      findingCount: 0,
      events: [],
    }
  }
  return map
}

export const initialReviewState = {
  status: 'idle', // 'idle' | 'running' | 'done' | 'cancelled' | 'error'
  sourceLabel: '',
  meta: null,
  detectedLanguage: null,
  analyzerStatuses: [],
  events: [],
  agents: createInitialAgents(),
  plan: null,
  verifyMeta: null,
  warnings: [],
  liveFindings: [],
  result: null,
  errorMessage: null,
}

function appendAgentEvent(agents, rawEvent, nextStatus, extra = {}) {
  const key = normalizeAgentKey(rawEvent?.agent)
  const prev = agents[key] || {
    key,
    label: key,
    status: 'waiting',
    durationMs: null,
    findingCount: 0,
    events: [],
  }

  const updated = {
    ...prev,
    status: nextStatus || prev.status,
    durationMs:
      typeof extra.durationMs === 'number' ? extra.durationMs : prev.durationMs,
    findingCount:
      typeof extra.findingCount === 'number'
        ? extra.findingCount
        : prev.findingCount,
    events: [...prev.events, rawEvent],
  }

  return {
    ...agents,
    [key]: updated,
  }
}

function sumDuration(prevMs, nextMs) {
  if (typeof nextMs !== 'number') {
    return prevMs
  }
  return (prevMs ?? 0) + nextMs
}

function addUniqueWarning(warnings, warningItem) {
  const alreadyExists = warnings.some(
    (w) => w.message === warningItem.message,
  )
  return alreadyExists ? warnings : [...warnings, warningItem]
}

export function filterPlanReasons(reasons) {
  if (!Array.isArray(reasons)) {
    return []
  }
  return reasons.filter((entry) => {
    const target = String(entry?.target || '').trim().toLowerCase()
    return ALLOWED_PLAN_TARGETS.has(target)
  })
}

export function splitSourceTags(source) {
  if (!source || typeof source !== 'string') {
    return []
  }
  return source
    .split('+')
    .map((part) => part.trim())
    .filter(Boolean)
}

function stopRunningAgents(agents) {
  const updated = { ...agents }
  for (const key of Object.keys(updated)) {
    if (updated[key].status === 'running') {
      updated[key] = { ...updated[key], status: 'waiting' }
    }
  }
  return updated
}

export function reviewReducer(state, action) {
  const payload = action.payload

  switch (action.type) {
    case 'RESET':
      return {
        ...initialReviewState,
        agents: createInitialAgents(),
      }

    case 'REPLAY_START':
    case 'LIVE_START':
      return {
        ...initialReviewState,
        agents: createInitialAgents(),
        status: 'running',
        sourceLabel:
          action.sourceLabel ||
          (action.type === 'LIVE_START'
            ? 'Live stream'
            : 'Replay (recorded)'),
      }

    case 'LOAD_SAVED': {
      const savedTrace = Array.isArray(action.trace) ? action.trace : []
      let nextState = {
        ...initialReviewState,
        agents: createInitialAgents(),
        status: 'done',
        sourceLabel: action.sourceLabel || 'Saved review',
      }
      for (const evt of savedTrace) {
        if (evt && evt.type) {
          nextState = reviewReducer(nextState, {
            type: evt.type,
            payload: evt,
          })
        }
      }
      if (action.result) {
        nextState = reviewReducer(nextState, {
          type: 'result',
          payload: action.result,
        })
      }
      return {
        ...nextState,
        sourceLabel: action.sourceLabel || 'Saved review',
      }
    }

    case 'CANCEL_REVIEW':
      return {
        ...state,
        status: 'cancelled',
        agents: stopRunningAgents(state.agents),
        errorMessage: null,
      }

    case 'CONNECTION_ERROR':
      return {
        ...state,
        status: 'error',
        agents: stopRunningAgents(state.agents),
        errorMessage:
          action.message || 'Lost connection while streaming the review.',
      }

    case 'started': {
      const agents = appendAgentEvent(state.agents, payload, 'running')
      return {
        ...state,
        status: 'running',
        meta: payload?.data || state.meta,
        events: [...state.events, payload],
        agents,
      }
    }

    case 'tool_call': {
      const agents = appendAgentEvent(state.agents, payload, 'running')
      return {
        ...state,
        events: [...state.events, payload],
        agents,
      }
    }

    case 'tool_result': {
      const key = normalizeAgentKey(payload?.agent)
      const prevDur = state.agents[key]?.durationMs
      const agents = appendAgentEvent(state.agents, payload, 'running', {
        durationMs: sumDuration(prevDur, payload?.duration_ms),
      })
      const analyzerName = payload?.data?.analyzer
      const analyzerStatuses = analyzerName
        ? [
            ...state.analyzerStatuses.filter((a) => a.name !== analyzerName),
            {
              name: analyzerName,
              status: payload?.data?.status || (payload?.data?.ok ? 'ran' : 'skipped'),
              reason: payload?.data?.reason || '',
            },
          ]
        : state.analyzerStatuses
      return {
        ...state,
        events: [...state.events, payload],
        agents,
        analyzerStatuses,
      }
    }

    case 'thinking': {
      const agents = appendAgentEvent(state.agents, payload, 'running')
      const detectedLanguage =
        payload?.data?.detected_language || state.detectedLanguage
      return {
        ...state,
        events: [...state.events, payload],
        agents,
        detectedLanguage,
      }
    }

    case 'plan': {
      const agents = appendAgentEvent(state.agents, payload, 'done')
      const planData = payload?.data || {}
      const plannedSpecialists = Array.isArray(planData.specialists)
        ? planData.specialists
        : []
      const plannedSet = new Set(plannedSpecialists)
      for (const specKey of ALLOWED_PLAN_TARGETS) {
        if (!plannedSet.has(specKey) && agents[specKey]?.status === 'waiting') {
          agents[specKey] = {
            ...agents[specKey],
            status: 'skipped',
          }
        }
      }
      return {
        ...state,
        events: [...state.events, payload],
        agents,
        plan: {
          specialists: plannedSpecialists,
          chunkIndices: Array.isArray(planData.chunk_indices)
            ? planData.chunk_indices
            : [],
          reasons: filterPlanReasons(planData.reasons),
          reasoning: planData.reasoning || '',
        },
      }
    }

    case 'agent_start': {
      const agents = appendAgentEvent(state.agents, payload, 'running')
      return {
        ...state,
        events: [...state.events, payload],
        agents,
      }
    }

    case 'finding': {
      const key = normalizeAgentKey(payload?.agent)
      const prevCount = state.agents[key]?.findingCount || 0
      const agents = appendAgentEvent(state.agents, payload, 'running', {
        findingCount: prevCount + 1,
      })
      const liveFindings = payload?.data
        ? [...state.liveFindings, { ...payload.data, unverified: true }]
        : state.liveFindings
      return {
        ...state,
        events: [...state.events, payload],
        agents,
        liveFindings,
      }
    }

    case 'verify': {
      const agents = appendAgentEvent(state.agents, payload, 'running', {
        durationMs: payload?.duration_ms ?? state.agents.verifier?.durationMs,
      })
      return {
        ...state,
        events: [...state.events, payload],
        agents,
        verifyMeta: payload?.data || state.verifyMeta,
      }
    }

    case 'agent_done': {
      const key = normalizeAgentKey(payload?.agent)
      const prev = state.agents[key]
      const nextStatus = prev?.status === 'failed' ? 'failed' : 'done'
      const reportedCount = payload?.data?.findings_count
      const agents = appendAgentEvent(state.agents, payload, nextStatus, {
        durationMs: payload?.duration_ms ?? prev?.durationMs,
        findingCount:
          typeof reportedCount === 'number'
            ? reportedCount
            : prev?.findingCount ?? 0,
      })
      return {
        ...state,
        events: [...state.events, payload],
        agents,
      }
    }

    case 'warning': {
      const key = normalizeAgentKey(payload?.agent)
      const msg = String(payload?.message || '')
      const indicatesFailure =
        /failed|skipped|exceeded|reached|unavailable/i.test(msg)
      const nextStatus = indicatesFailure
        ? 'failed'
        : state.agents[key]?.status || 'running'
      const agents = appendAgentEvent(state.agents, payload, nextStatus)
      const warnings = addUniqueWarning(state.warnings, {
        id: payload?.id || `warn-${state.warnings.length + 1}`,
        agent: payload?.agent || 'orchestrator',
        message: msg,
        timestamp: payload?.timestamp || '',
      })
      return {
        ...state,
        events: [...state.events, payload],
        agents,
        warnings,
      }
    }

    case 'done': {
      const agents = appendAgentEvent(state.agents, payload, 'done', {
        durationMs: payload?.duration_ms ?? state.agents.orchestrator?.durationMs,
      })
      return {
        ...state,
        status: 'done',
        events: [...state.events, payload],
        agents,
        result: payload?.data || state.result,
      }
    }

    case 'result': {
      const failedSet = new Set(payload?.failed_agents || [])
      const updatedAgents = { ...state.agents }
      for (const failedName of failedSet) {
        const key = normalizeAgentKey(failedName)
        if (updatedAgents[key]) {
          updatedAgents[key] = {
            ...updatedAgents[key],
            status: 'failed',
          }
        }
      }

      let warnings = state.warnings
      for (const msg of payload?.warnings || []) {
        warnings = addUniqueWarning(warnings, {
          id: `res-warn-${warnings.length + 1}`,
          agent: 'orchestrator',
          message: msg,
          timestamp: '',
        })
      }

      return {
        ...state,
        status: 'done',
        agents: updatedAgents,
        warnings,
        result: payload,
      }
    }

    case 'error': {
      const message =
        typeof payload === 'string'
          ? payload
          : payload?.message || 'An error occurred during code review.'
      const agents =
        payload && typeof payload === 'object'
          ? appendAgentEvent(state.agents, payload, 'failed')
          : stopRunningAgents(state.agents)
      return {
        ...state,
        status: 'error',
        errorMessage: message,
        events:
          payload && typeof payload === 'object'
            ? [...state.events, payload]
            : state.events,
        agents,
      }
    }

    default:
      return state
  }
}
