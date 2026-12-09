<div align="center">

# TaskPilot AI

### *You Set the Goal. AI Gets It Done.*

An autonomous AI task execution platform that turns natural-language objectives into planned, tool-executed, and verified outcomes.

[![Live Demo](https://img.shields.io/badge/Live%20App-taskpilot--ai--self.vercel.app-FF805C?style=for-the-badge)](https://taskpilot-ai-self.vercel.app/)
[![AI Workspace](https://img.shields.io/badge/AI%20Workspace-Launch-202020?style=for-the-badge)](https://taskpilot-ai-self.vercel.app/workspace)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React%2019-Vite-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Orchestration-191919?style=for-the-badge)](https://langchain-ai.github.io/langgraph/)

**Live Website:** [https://taskpilot-ai-self.vercel.app/](https://taskpilot-ai-self.vercel.app/)  
**AI Workspace:** [https://taskpilot-ai-self.vercel.app/workspace](https://taskpilot-ai-self.vercel.app/workspace)

</div>

---

## Overview

Traditional AI assistants answer questions but leave execution to the user. **TaskPilot AI** acts as an autonomous personal operator that:

1. **Understands** natural-language objectives and complexity.
2. **Decomposes** goals into dependency-aware execution steps.
3. **Selects** appropriate tools from a permission-gated registry.
4. **Executes** multi-step workflows with automatic retry recovery.
5. **Pauses** for human approval before sensitive external actions.
6. **Verifies** outputs against the original objective and stores reusable context in AI Memory.

---

## Autonomous Execution Pipeline

```text
USER INPUT
    │
    ▼
AI TASK UNDERSTANDING (Gemini)
    │
    ▼
TASK DECOMPOSITION & EXECUTION PLANNING
    │
    ▼
DECISION ENGINE ──► Human Approval Gate (for sensitive tools)
    │
    ▼
TOOL SELECTION & EXECUTION (with retryable error recovery)
    │
    ▼
RESULT VERIFICATION ──► Auto-save verified summary to AI Memory
    │
    ▼
FINAL RESULT
```

---

## Key Features

- **LangGraph State-Machine Orchestration:** Explicit graph nodes (`understand_and_plan`, `decision_engine`, `execute_step`, `verify_results`) with dependency resolution and cycle detection.
- **Google Gemini Reasoning Engine:** Structured JSON planning and result verification via the `google-genai` SDK.
- **Controlled Tool Registry & Live Probes:**
  - **Google Gemini (`gemini_reasoning`)** — Multi-step synthesis and reasoning.
  - **DuckDuckGo Search (`web_search`)** — Live web search via `ddgs` returning structured title, URL, and snippet results (no API key required).
  - **Playwright Browser (`browser_automation`)** — Headless browser extraction with SSRF URL validation (blocks localhost/private IPs).
  - **Gmail & Google Calendar (`gmail`, `google_calendar`)** — Google OAuth 2.0 integration with mandatory human approval before sending emails or creating events.
  - **GitHub (`github`)** — Repository metadata and issue inspection via REST API.
  - **Live Connection Testing:** Dedicated `Test Connection` probes reporting honest statuses (`Connected`, `Missing Credentials`, `Connection Failed`, `Permission Required`).
- **Human-in-the-Loop Governance:** Approval/rejection controls, active task cancellation, and runtime tool enable/disable policies in Settings.
- **Persistent AI Memory:** Categorized memories (`preference`, `task_context`, `execution_summary`, `fact`) retrieved automatically during planning, with optional Supabase sync.
- **8-Page Editorial Dark SaaS UI:** Dashboard, AI Workspace, Workflow, Tools & Integrations, Task History, Memory, Execution Analytics (Recharts), and Settings.

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 19, Vite 6, Tailwind CSS v4, React Router, Lucide React, Recharts |
| **Backend** | Python, FastAPI, Uvicorn, Pydantic v2, HTTPX |
| **AI & Orchestration** | Google GenAI SDK (`google-genai`), LangGraph, LangChain Core |
| **External Tools** | DuckDuckGo Search (`ddgs`), Playwright, GitHub REST API, Google OAuth 2.0 (Gmail & Calendar) |
| **Persistence** | Atomic JSON stores + optional Supabase / PostgreSQL (`backend/supabase_schema.sql`) |
| **Deployment** | Vercel (Unified Frontend + Python Serverless API), Netlify (Frontend), Render (Backend) |

---

## Project Structure

```text
TaskPilot-AI/
├── api/                  # Vercel Python serverless entrypoint (api/index.py)
├── backend/
│   ├── agent/            # Pydantic schemas, GeminiPlanner, LangGraph runner
│   ├── api/              # FastAPI routes and dependency wiring
│   ├── memory/           # TaskStore, MemoryStore, SettingsStore, OAuthTokenStore
│   ├── tools/            # ToolRegistry, DDGS search, Playwright SSRF guard, Google Workspace
│   ├── tests/            # Pytest suite (20 tests)
│   ├── main.py           # FastAPI application factory
│   └── requirements.txt
├── frontend/
│   ├── public/           # Static assets & Netlify _redirects
│   └── src/
│       ├── components/   # Layout, PageHeader, MetricCard, StatusBadge
│       ├── hooks/        # useHealth
│       ├── pages/        # 8 application views
│       └── services/     # API client
├── PROJECT.md            # Architecture specification & roadmap
├── vercel.json           # Unified Vercel frontend + /api/* routing
├── netlify.toml          # Netlify frontend build config
├── render.yaml           # Render backend blueprint
└── .env.example          # Environment variable template
```

---

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Service health and integration readiness |
| `GET` | `/api/tools` | Tool registry with live policy and connection status |
| `POST` | `/api/tools/{tool_name}/test` | Execute a real connectivity probe for a tool |
| `GET` | `/api/oauth/google/start` | Start Google OAuth 2.0 consent flow |
| `GET` | `/api/tasks` | List tasks with optional `status` and `search` filters |
| `POST` | `/api/tasks` | Submit a natural-language objective |
| `GET` | `/api/tasks/{task_id}` | Retrieve plan, steps, logs, verification, and output |
| `POST` | `/api/tasks/{task_id}/approve` | Approve or reject a pending sensitive step |
| `POST` | `/api/tasks/{task_id}/cancel` | Cancel an active or awaiting task |
| `GET/POST/DELETE` | `/api/memories` | Manage persistent AI memory records |
| `GET/PUT` | `/api/settings` | Read or update runtime model and governance policies |
| `GET` | `/api/analytics` | Aggregated execution metrics and daily trends |

---

## Local Development

### 1. Configure Environment Variables
```powershell
Copy-Item .env.example .env
```
Add your `GEMINI_API_KEY` (and any optional integration tokens) to `.env`. Never commit `.env` to version control.

### 2. Run Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000
```

### 3. Run Frontend
```powershell
cd frontend
npm install
npm run dev
```
Open **http://127.0.0.1:5173/** in your browser (API docs at **http://127.0.0.1:8000/docs**).

### 4. Run Tests & Production Build
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v

cd ..\frontend
npm run build
```

---

## Security Practices

- API keys and OAuth tokens are stored strictly server-side (`backend` environment / gitignored stores) and never exposed to the browser.
- Arbitrary AI-generated shell execution is disallowed; tools run through an explicit `ToolRegistry` allowlist.
- Browser automation enforces SSRF protection (`validate_public_url`) blocking `localhost`, loopback, link-local, and private network ranges.
- Sensitive external actions (`gmail`, `google_calendar`, `browser_automation`) require explicit human approval before execution.
