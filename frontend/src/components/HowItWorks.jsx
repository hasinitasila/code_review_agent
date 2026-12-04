import { useState } from 'react'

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

export function HowItWorks() {
  const [open, setOpen] = useState(false)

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
          onClick={() => setOpen((prev) => !prev)}
        >
          {open ? 'Hide how it works' : 'How it works'}
        </button>
      </div>

      {open && (
        <ol className="pipeline-steps-grid">
          {PIPELINE_STEPS.map((step) => (
            <li key={step.name} className="pipeline-step-card">
              <div className="pipeline-step-name">{step.name}</div>
              <div className="pipeline-step-detail">{step.detail}</div>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
