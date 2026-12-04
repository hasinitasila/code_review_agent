import { useEffect, useState } from 'react'
import './App.css'

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000'

function App() {
  const [status, setStatus] = useState('checking')

  useEffect(() => {
    let cancelled = false

    async function checkHealth() {
      try {
        const res = await fetch(`${API_BASE_URL}/health`)
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`)
        }
        const data = await res.json()
        if (!cancelled) {
          setStatus(data?.status === 'ok' ? 'connected' : 'disconnected')
        }
      } catch {
        if (!cancelled) {
          setStatus('disconnected')
        }
      }
    }

    checkHealth()
    return () => {
      cancelled = true
    }
  }, [])

  const badgeConfig = {
    checking: { className: 'badge-checking', label: 'Checking backend...' },
    connected: { className: 'badge-connected', label: 'Backend connected' },
    disconnected: { className: 'badge-disconnected', label: 'Backend disconnected' },
  }[status]

  return (
    <main className="page">
      <section className="card">
        <span className="eyebrow">Agentic AI Prototype</span>
        <h1 className="title">Code Review Agent</h1>
        <p className="subtitle">
          Multi-agent code reviewer with static analysis tools and live reasoning traces.
          Step 1 scaffold is ready.
        </p>
        <div className="status-row">
          <span className="status-label">API Status</span>
          <span className={`badge ${badgeConfig.className}`}>
            <span className="badge-dot" aria-hidden="true" />
            {badgeConfig.label}
          </span>
        </div>
      </section>
    </main>
  )
}

export default App
