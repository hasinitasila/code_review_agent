import { useState } from 'react'
import './HowItWorks.css'

const PIPELINE_STEPS = [
  {
    name: '1. Prepare',
    detail: 'Validates input length and parses unified diffs or code.',
  },
  {
    name: '2. Observe (tools)',
    detail: 'Runs AST metrics, code chunking, Ruff, and Bandit safely.',
  },
  {
    name: '3. Plan',
    detail: 'Selects relevant specialist reviewers and target code chunks.',
  },
  {
    name: '4. Specialists',
    detail: 'Bug, Security, Performance, and Style agents review chunks.',
  },
  {
    name: '5. Verifier',
    detail: 'Merges cross-source duplicates, drops false positives, and summarizes.',
  },
  {
    name: '6. Validation',
    detail: 'Checks line bounds deterministically and sorts final findings.',
  },
]

export function HowItWorks({ open: controlledOpen, onToggle }) {
  const [internalOpen, setInternalOpen] = useState(false)
  const isControlled = typeof controlledOpen === 'boolean'
  const open = isControlled ? controlledOpen : internalOpen

  function handleToggle() {
    if (onToggle) {
      onToggle()
    } else {
      setInternalOpen((prev) => !prev)
    }
  }

  return (
    <section className="how-it-works" aria-label="Pipeline overview">
      <div className="how-it-works-bar">
        <span className="how-it-works-caption">
          Six-stage agentic pipeline combining static tools with specialist LLMs
        </span>
        <button
          type="button"
          className="how-toggle-btn"
          aria-expanded={open}
          onClick={handleToggle}
        >
          {open ? 'Hide how it works' : 'How it works'}
        </button>
      </div>

      {open && (
        <>
          <ol className="pipeline-steps-grid">
            {PIPELINE_STEPS.map((step) => (
              <li key={step.name} className="pipeline-step-card">
                <div className="pipeline-step-name">{step.name}</div>
                <div className="pipeline-step-detail">{step.detail}</div>
              </li>
            ))}
          </ol>
          <p className="how-risk-note">
            <strong>Risk score (0–100):</strong> weighted sum of findings by
            severity (critical 25, high 10, medium 4, low 1, info 0), capped at
            100.
          </p>
          <p className="how-risk-note">
            <strong>Review comparison:</strong> matches findings one-to-one
            across runs (ignoring unstable IDs) when category matches, title is
            identical or shares &ge;60% words, and line ranges are within 3
            lines.
          </p>
        </>
      )}
    </section>
  )
}
