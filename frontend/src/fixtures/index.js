const rawModules = import.meta.glob('./stream_*.txt', {
  query: '?raw',
  import: 'default',
  eager: true,
})

const FIXTURE_DEFINITIONS = [
  {
    id: 'mock',
    filename: 'stream_buggy_app.txt',
    label: 'Mock',
    description: 'Clean recorded mock review of buggy_app.py',
  },
  {
    id: 'gemini',
    filename: 'stream_buggy_app_gemini.txt',
    label: 'Gemini (recorded)',
    description: 'Recorded Gemini run with one 503 retry warning',
  },
  {
    id: 'degraded',
    filename: 'stream_buggy_app_degraded.txt',
    label: 'Degraded (recorded)',
    description: 'Recorded partial review where some agents failed',
  },
]

export const AVAILABLE_FIXTURES = FIXTURE_DEFINITIONS.flatMap((def) => {
  const content = rawModules[`./${def.filename}`]
  if (typeof content !== 'string' || !content.trim()) {
    return []
  }
  return [{ ...def, rawText: content }]
})
