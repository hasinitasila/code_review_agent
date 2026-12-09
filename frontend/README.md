# CodeReview Agent Frontend

The frontend is a React 19 single-page application built with Vite. It uses `HashRouter` so routes work when served from a static host, and CodeMirror 6 for code input and read-only finding evidence, fixes, and diffs.

## Run locally

Install dependencies from this directory with `npm install`. Start the Vite development server with `npm run dev` and open <http://localhost:5173>. The Vite dev server proxies API requests to the backend at `http://localhost:8000`; start the backend separately as described in the repository [README](../README.md#running-both-servers).

## Commands

```sh
npm test       # Vitest component and behavior tests
npm run lint   # Oxlint
npm run build  # Production bundle in dist/
npm run preview # Serve the production build locally
```

## Main routes and flow

- `/` — dashboard with review metrics and recent runs.
- `/new` — compose a review, view live progress and agent trace, then inspect findings in the same workspace. `/review/live` redirects here for older links.
- `/reviews` and `/reviews/:id` — browse history and open a saved, read-only review.
- `/settings` and `/help` — preferences, backend status, and usage guidance.

The application shell owns navigation, theme, sidebar, and the Ctrl/Cmd+K command palette. Review state is provided by `src/context/ReviewContext.jsx`; the composer and results views are assembled in `src/components/ReviewWorkspace.jsx`. Finding presentation and actions live under `src/components/findings/` and `src/components/FindingsTab.jsx`.

See the root README for backend configuration, Gemini setup, API details, and batch review limits.
