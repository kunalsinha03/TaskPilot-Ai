# TaskPilot AI

**Tagline:** You Set the Goal. AI Gets It Done.

TaskPilot AI is an autonomous AI task execution platform built with React + Vite + Tailwind CSS on the frontend and FastAPI + Google GenAI + LangGraph on the backend.

## Project Structure

- `backend/` — FastAPI server, LangGraph agent orchestration, tool registry, and memory layer
- `frontend/` — React + Vite editorial SaaS dashboard and autonomous AI workspace
- `design-reference/` — Design assets and reference exports
- `PROJECT.md` — Full architecture, feature specification, and development roadmap

## Quick Start

### Backend
```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn main:app --reload
```

### Frontend
```powershell
cd frontend
npm run dev
```
