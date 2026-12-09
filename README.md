# TaskPilot AI

**Tagline:** You Set the Goal. AI Gets It Done.

**Live App:** https://taskpilot-ai-self.vercel.app/  
**AI Workspace:** https://taskpilot-ai-self.vercel.app/workspace

TaskPilot AI is an autonomous AI task execution platform that transforms natural-language objectives into planned, tool-executed, and verified outcomes.

---

## Core Capabilities

- **Autonomous Agent Pipeline (LangGraph):** `User Input → AI Task Understanding → Task Decomposition → Execution Planning → Decision Engine → Tool Selection → Tool Execution (with retries) → Result Verification → Final Result`
- **Google Gemini Reasoning Engine:** Structured planning, synthesis, and verification via the Google GenAI SDK (`google-genai`).
- **Controlled Tool Registry & Live Connectivity Probes:**
  - **Google Gemini** (`gemini_reasoning`)
  - **DuckDuckGo Search** (`web_search` via `ddgs` — no API key required)
  - **Playwright Browser Automation** (`browser_automation` with SSRF URL validation)
  - **Gmail & Google Calendar** (`gmail`, `google_calendar` via Google OAuth 2.0 + human approval)
  - **GitHub** (`github` repository metadata and issues)
- **Human-in-the-Loop Governance:** Explicit approval gates before sensitive external actions, task cancellation, and runtime tool permission policies.
- **Persistent AI Memory:** Categorized context (`preference`, `task_context`, `execution_summary`, `fact`) retrieved automatically during planning, with optional Supabase sync.
- **8-Page Editorial Dark UI:** Dashboard, AI Workspace, Workflow, Tools & Integrations, Task History, Memory, Analytics (Recharts), and Settings.

---

## Project Structure

- `api/` — Vercel Serverless Python entrypoint (`api/index.py`)
- `backend/` — FastAPI server, LangGraph agent orchestration, tool registry, memory/settings stores, and `pytest` suite
- `frontend/` — React 19 + Vite + Tailwind CSS v4 frontend
- `PROJECT.md` — Full architecture, feature specification, and roadmap
- `vercel.json` / `netlify.toml` / `render.yaml` — Deployment configurations

---

## Local Development

### 1. Environment Setup
Copy `.env.example` to `.env` in the project root and set your `GEMINI_API_KEY` (and any optional integration credentials):

```powershell
Copy-Item .env.example .env
```

### 2. Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000
```

### 3. Frontend
```powershell
cd frontend
npm install
npm run dev
```

### 4. Run Tests & Production Build
```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v

cd ..\frontend
npm run build
```

---

## Deployment

### Vercel (Full-Stack: Frontend + FastAPI Backend)
- Leave **Root Directory** as `./` (`vercel.json` builds `frontend/dist` and routes `/api/*` to `api/index.py`).
- Add `GEMINI_API_KEY` (and optional `GEMINI_MODEL`, `GITHUB_TOKEN`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`) in Vercel **Environment Variables**.
- Leave `VITE_API_BASE_URL` unset so the frontend uses same-origin `/api/...` automatically.

### Netlify (Frontend)
- Configured via `netlify.toml` (`base = "frontend"`, `command = "npm run build"`, `publish = "dist"`).
- Set `VITE_API_BASE_URL` to your deployed backend URL.
