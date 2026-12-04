import { useEffect, useState } from 'react'
import './App.css'

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

function App() {
  const [status, setStatus] = useState('checking')
  const [llmMode, setLlmMode] = useState(null)

  useEffect(() => {
    let cancelled = false

    async function loadStatus() {
      try {
        const healthRes = await fetch(`${API_BASE_URL}/health`)
        if (!healthRes.ok) {
          throw new Error(`HTTP ${healthRes.status}`)
        }
        const healthData = await healthRes.json()
        const isConnected = healthData?.status === 'ok'

        if (!cancelled) {
          setStatus(isConnected ? 'connected' : 'disconnected')
        }

        if (isConnected) {
          const configRes = await fetch(`${API_BASE_URL}/config/status`)
          if (configRes.ok) {
            const configData = await configRes.json()
            if (!cancelled) {
              setLlmMode(configData.mock_mode ? 'mock' : 'live')
            }
          }
        }
      } catch {
        if (!cancelled) {
          setStatus('disconnected')
          setLlmMode(null)
        }
      }
    }

    loadStatus()
    return () => {
      cancelled = true
    }
  }, [])

  const badgeConfig = {
    checking: { className: 'badge-checking', label: 'Checking backend...' },
    connected: { className: 'badge-connected', label: 'Backend connected' },
    disconnected: { className: 'badge-disconnected', label: 'Backend disconnected' },
  }[status]

  const modeBadgeConfig =
    llmMode === 'mock'
      ? { className: 'badge-mock', label: 'Mock mode' }
      : llmMode === 'live'
        ? { className: 'badge-connected', label: 'Gemini live' }
        : null

  return (
    <main className="page">
      <section className="card">
        <span className="eyebrow">Agentic AI Prototype</span>
        <h1 className="title">Code Review Agent</h1>
        <p className="subtitle">
          Multi-agent code reviewer with static analysis tools and live reasoning traces.
          Backend core and LLM client layer are ready.
        </p>
        <div className="status-row">
          <span className="status-label">API Status</span>
          <div className="badges-group">
            <span className={`badge ${badgeConfig.className}`}>
              <span className="badge-dot" aria-hidden="true" />
              {badgeConfig.label}
            </span>
            {modeBadgeConfig && (
              <span className={`badge ${modeBadgeConfig.className}`}>
                <span className="badge-dot" aria-hidden="true" />
                {modeBadgeConfig.label}
              </span>
            )}
          </div>
        </div>
      </section>
    </main>
  )
}

export default App
