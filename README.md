# CampusDrive AI

**Autonomous Campus Recruitment Workflow Agent** — Complete Hackathon Implementation (Milestones 1–4).

CampusDrive AI helps college students manage the end-to-end campus placement lifecycle: extracting structured requirements from recruitment notification PDFs, evaluating eligibility deterministically, generating personalized interview preparation plans, scheduling study sessions around real Google Calendar availability, and gating external actions behind explicit human approval.

---

## Problem Statement

College placement seasons flood students with unstructured PDF notifications, varying CGPA/batch cutoffs, overlapping deadlines, and tight interview prep windows. Students often miss eligibility details, struggle to prioritize skill gaps, and manually juggle study schedules. CampusDrive AI automates the workflow while keeping the student in control of every external action.

---

## Implemented Features

### Milestone 1 — Project Foundation
- FastAPI backend with SQLAlchemy ORM and automatic SQLite schema initialization (`campusdrive.db`).
- React + Vite + Tailwind CSS dashboard with responsive sidebar navigation and live `/api/health` connection status.

### Milestone 2 — Recruitment Intelligence
- **PDF Extraction:** Safe, temporary-file-managed PyMuPDF (`pymupdf`) extraction enforcing `.pdf` extension, 10 MB size limit, `%PDF-` header validation, and non-empty text checks.
- **Structured Gemini Extraction:** Configurable Gemini REST integration (`gemini-3.5-flash-lite`) extracting company, role, batch, minimum CGPA, required skills, location, deadlines, CTC, job description, and selection process with Pydantic validation and SHA-256 duplicate-upload prevention.

### Milestone 3 — Autonomous Recruitment Agent
- **Deterministic Eligibility Evaluation:** Explicit backend rules evaluate `eligible_batch`, `minimum_cgpa`, `required_skills`, and `application_deadline`, clearly reporting reasons and missing student/recruitment information.
- **Personalized Preparation Plans:** For eligible students, Gemini generates a structured JSON study plan validated by Pydantic and persisted as `PreparationTask` records with timeline-based due dates.
- **Controlled Orchestration & Audit Trail:** Explicit `ToolRegistry`, duplicate execution prevention, `Approval` queue, and `AgentExecution` audit logs.

### Milestone 4 — Google Calendar Integration
- **Google OAuth 2.0:** Authorization Code flow requesting least-privilege scopes (`calendar.events` and `calendar.freebusy`), protected by HMAC-SHA256 signed one-time `OAuthStateNonce` replay protection.
- **Encrypted Token Storage:** Access and refresh tokens encrypted at rest using `Fernet` (`TOKEN_ENCRYPTION_KEY`) with automatic refresh before expiry.
- **FreeBusy Availability:** Queries busy intervals only (never personal event titles, descriptions, or attendees) and converts slots using the student's IANA timezone.
- **Approval-Gated Event Creation:** Proposes study slots avoiding busy blocks and past dates (`pending_approval`), requires explicit user confirmation before calling `events.insert`, uses deterministic SHA-256 base32hex event IDs for `409 Conflict` / timeout recovery, supports individual rejection, and prevents duplicate event creation.

---

## Technology Stack & Architecture

- **Frontend:** React 18, Vite 6, JavaScript, Tailwind CSS v4, React Router v6, Lucide Icons, Vitest + React Testing Library
- **Backend:** Python 3.11, FastAPI, SQLAlchemy 2, SQLite, Pydantic v2, PyMuPDF, `httpx`, `cryptography` (Fernet), `google-auth`, `google-auth-oauthlib`, `google-api-python-client`, Pytest

```text
CampusDrive-AI/
  frontend/
    src/
      components/        # AppLayout, EmptyState, PageHeader, StatCard, StatusBadge
      pages/             # Dashboard, StudentProfile, Recruitment, PreparationTasks, Calendar, AgentActivity
      services/api.js    # Typed fetch wrappers for backend REST API
      tests/             # Vitest component & workflow tests
    package.json
    vite.config.js
  backend/
    app/
      api/               # health, recruitments, students, tasks, agent, dashboard, calendar
      core/config.py     # Pydantic Settings loaded from .env
      database/          # SQLAlchemy engine, session, init_db + SQLite column migrations
      models/            # Student, Recruitment, Application, PreparationTask, AgentExecution, Approval,
                         # OAuthStateNonce, GoogleOAuthToken, CalendarEventProposal
      schemas/           # Pydantic validation schemas
      services/          # pdf_service, gemini_service, eligibility_service, agent_service,
                         # google_oauth_service, calendar_service
    tests/               # Pytest unit & API route tests
    main.py
    requirements.txt
  .env.example
  .gitignore
  README.md
```

### Key API Endpoints

- **Health & Dashboard:** `GET /api/health`, `GET /api/dashboard/summary`
- **Students:** `GET /api/students`, `POST /api/students`, `GET /api/students/{student_id}`, `PUT /api/students/{student_id}`
- **Recruitments:** `POST /api/recruitments/upload`, `GET /api/recruitments`, `GET /api/recruitments/{recruitment_id}`
- **Agent & Tasks:** `POST /api/agent/run`, `GET /api/agent/executions`, `GET /api/agent/approvals`, `POST /api/agent/approvals/{approval_id}/decision`, `GET /api/tasks`, `PATCH /api/tasks/{task_id}`
- **Google Calendar:** `GET /api/calendar/auth/url`, `GET /api/calendar/auth/callback`, `GET /api/calendar/status`, `POST /api/calendar/auth/disconnect`, `GET /api/calendar/availability`, `POST /api/calendar/propose`, `GET /api/calendar/proposals`, `GET /api/calendar/proposals/{proposal_id}`, `POST /api/calendar/proposals/{proposal_id}/approve`, `POST /api/calendar/proposals/{proposal_id}/reject`

---

## Windows PowerShell Setup

### 1. Environment Configuration

Copy `.env.example` to `backend\.env` (or project root `.env` when running from root):

```powershell
Copy-Item .env.example backend\.env
```

Generate keys for `TOKEN_ENCRYPTION_KEY` (valid Fernet key) and `OAUTH_STATE_SECRET` in PowerShell:

```powershell
cd backend
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; import secrets; print('TOKEN_ENCRYPTION_KEY=' + Fernet.generate_key().decode()); print('OAUTH_STATE_SECRET=' + secrets.token_hex(32))"
```

Update `backend\.env` with your own values (never commit `.env`):
- `GEMINI_API_KEY` and `GEMINI_MODEL=gemini-3.5-flash-lite`
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI=http://localhost:8000/api/calendar/auth/callback`
- `TOKEN_ENCRYPTION_KEY`, `OAUTH_STATE_SECRET`
- `FRONTEND_BASE_URL=http://localhost:5173`, `VITE_API_BASE_URL=http://localhost:8000`

### 2. Google Cloud OAuth Configuration

1. In Google Cloud Console, create an **OAuth 2.0 Client ID** (Application type: **Web application**).
2. Enable the **Google Calendar API**.
3. Configure the OAuth Consent Screen with these **least-privilege scopes**:
   - `https://www.googleapis.com/auth/calendar.events`
   - `https://www.googleapis.com/auth/calendar.freebusy`
4. Add `http://localhost:8000/api/calendar/auth/callback` as an **Authorized redirect URI**.

### 3. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 4. Frontend Setup

```powershell
cd frontend
npm install
```

---

## Running the Application (Windows PowerShell)

### Start the Backend (Port 8000)

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

### Start the Frontend (Port 5173)

```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173` in your browser.

---

## Testing Commands

### Backend Tests (Pytest)

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

### Frontend Tests (Vitest) & Production Build

```powershell
cd frontend
npm test
npm run build
```

---

## Security & Privacy Design

- **Prompt Injection Defense:** PDF text and recruitment descriptions are wrapped in untrusted-data delimiters (`<UNTRUSTED_PDF_TEXT>`, `<UNTRUSTED_RECRUITMENT_DATA>`); Gemini never receives tool definitions or execution authority.
- **Deterministic Eligibility:** Eligibility decisions are computed in Python (`EligibilityService`), never delegated to the LLM.
- **OAuth Replay & CSRF Protection:** One-time HMAC-SHA256 `state` with 10-minute expiration and atomic `OAuthStateNonce` consumption.
- **Token Protection:** OAuth tokens are encrypted with `Fernet` in SQLite and never returned in API responses, redirects, or `AgentExecution` logs.
- **Least-Privilege Calendar Access:** Uses `calendar.freebusy` (busy intervals only) and `calendar.events`; never requests `calendar.readonly`.
- **Human-in-the-Loop Gate:** No Google Calendar event is created until the student explicitly approves the proposal.

---

## Current Limitations

- **Single-User Demo Mode:** No user login, JWT, or session authentication is implemented yet; `student_id` is passed by the client and validated against database records, so multi-user isolation is not claimed.
- **Notification PDFs Only:** PDF extraction targets **campus recruitment notifications**, not student resume PDFs.
- **No OCR:** Scanned or image-only PDFs without an embedded text layer are rejected (`422`).
- **No Auto-Submission or Email Sending:** Automated job application submission and Gmail integration are not implemented.

---

## Demo Walkthrough

1. **Dashboard (`/`):** Confirm the top-right badge shows `API Connected` and view live opportunity, task, and calendar sync metrics.
2. **Student Profile (`/profile`):** Create or edit a student profile with batch, CGPA, skills, and preferred IANA timezone (e.g., `Asia/Kolkata`).
3. **Recruitment Opportunities (`/opportunities`):** Upload a placement notification PDF (up to 10 MB) and inspect the structured fields extracted by PyMuPDF + Gemini.
4. **Agent Activity (`/agent-activity`):** Select the student and opportunity, click **Run Eligibility & Plan**, and review the deterministic eligibility reasons, generated preparation tasks, and audit log.
5. **Preparation Tasks (`/preparation`):** Review generated tasks, due dates, and update task progress.
6. **Calendar Sync (`/calendar`):** Click **Connect Google Calendar**, run **Check Availability** (FreeBusy), click **Generate Schedule Proposals**, and **Approve** (with confirmation) or **Reject** individual study sessions.
