# Code Review Agent

Code Review Agent is an agentic AI prototype that coordinates an orchestrator and specialist reviewers (covering bugs, security, performance, and style) equipped with static analysis tools and an LLM to inspect code changes and stream live review progress to a clean web interface.

## Prerequisites

- Python 3.10+
- Node.js 18+
- Git

## How to Run

### 1. Backend (FastAPI)

```powershell
cd D:\codereview\backend
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --port 8000
```

The backend API will be available at `http://localhost:8000` (health check: `http://localhost:8000/health`).

### 2. Frontend (React + Vite)

```powershell
cd D:\codereview\frontend
npm run dev
```

The frontend will be available at `http://localhost:5173`.

## Documentation

- [Project Plan](docs/PLAN.md)
- [Backend API & SSE Contract](docs/API.md)
