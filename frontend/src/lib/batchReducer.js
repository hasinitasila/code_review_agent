import { initialReviewState, reviewReducer } from './reviewReducer'

export const initialBatchState = {
  status: 'idle', // 'idle' | 'running' | 'done' | 'cancelled' | 'error'
  files: [], // [{ index, path, language, mode, content, status, reason, reviewState, result }]
  selectedFileIndex: 0,
  limits: null,
  preSkipped: [],
  batchDone: null,
  errorMessage: '',
}

function updateFileAt(files, index, updater) {
  return files.map((item) =>
    item.index === index ? updater(item) : item,
  )
}

export function batchReducer(state, action) {
  const payload = action.payload

  switch (action.type) {
    case 'BATCH_RESET':
      return { ...initialBatchState }

    case 'BATCH_START': {
      const inputFiles = Array.isArray(action.files) ? action.files : []
      return {
        ...initialBatchState,
        status: 'running',
        selectedFileIndex: 0,
        files: inputFiles.map((f, idx) => ({
          index: idx,
          path: f.path,
          language: f.language || 'python',
          mode: f.mode || 'code',
          content: f.content || '',
          status: 'queued',
          reason: '',
          reviewState: { ...initialReviewState },
          result: null,
        })),
      }
    }

    case 'BATCH_SELECT_FILE':
      return {
        ...state,
        selectedFileIndex: action.index,
      }

    case 'BATCH_CANCEL':
      return {
        ...state,
        status: 'cancelled',
        files: state.files.map((f) =>
          f.status === 'running' || f.status === 'queued'
            ? {
                ...f,
                status: 'skipped',
                reason: 'Cancelled',
                reviewState: reviewReducer(f.reviewState, {
                  type: 'CANCEL_REVIEW',
                }),
              }
            : f,
        ),
      }

    case 'BATCH_CONNECTION_ERROR':
      return {
        ...state,
        status: 'error',
        errorMessage: action.message || 'Lost connection during batch review.',
      }

    case 'batch_started':
      return {
        ...state,
        limits: payload?.limits || state.limits,
        preSkipped: Array.isArray(payload?.pre_skipped)
          ? payload.pre_skipped
          : state.preSkipped,
      }

    case 'file_started': {
      const idx = payload?.index
      return {
        ...state,
        selectedFileIndex:
          state.files[state.selectedFileIndex]?.status === 'running'
            ? state.selectedFileIndex
            : idx,
        files: updateFileAt(state.files, idx, (f) => ({
          ...f,
          status: 'running',
          reviewState: reviewReducer(f.reviewState, {
            type: 'LIVE_START',
            sourceLabel: 'Batch stream',
          }),
        })),
      }
    }

    case 'file_result': {
      const idx = payload?.index
      const result = payload?.result || null
      return {
        ...state,
        files: updateFileAt(state.files, idx, (f) => ({
          ...f,
          status: 'done',
          result,
          reviewState: reviewReducer(f.reviewState, {
            type: 'result',
            payload: result,
          }),
        })),
      }
    }

    case 'file_error': {
      const idx = payload?.index
      const msg = payload?.message || 'File review failed.'
      return {
        ...state,
        files: updateFileAt(state.files, idx, (f) => ({
          ...f,
          status: 'failed',
          reason: msg,
          reviewState: reviewReducer(f.reviewState, {
            type: 'error',
            payload: msg,
          }),
        })),
      }
    }

    case 'batch_done': {
      const skippedMap = new Map(
        (payload?.skipped_files || []).map((s) => [s.path, s.reason]),
      )
      return {
        ...state,
        status: 'done',
        batchDone: payload || null,
        files: state.files.map((f) => {
          if (skippedMap.has(f.path) && f.status === 'queued') {
            return {
              ...f,
              status: 'skipped',
              reason: skippedMap.get(f.path) || 'Skipped',
            }
          }
          return f
        }),
      }
    }

    default: {
      const fileIndex = payload?.file_index
      if (typeof fileIndex === 'number') {
        return {
          ...state,
          files: updateFileAt(state.files, fileIndex, (f) => ({
            ...f,
            reviewState: reviewReducer(f.reviewState, {
              type: action.type,
              payload,
            }),
          })),
        }
      }
      return state
    }
  }
}
