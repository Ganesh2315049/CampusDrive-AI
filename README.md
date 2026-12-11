# CampusDrive AI

**Autonomous Campus Recruitment Workflow Agent** — Complete Implementation (Milestones 1–6).

CampusDrive AI helps college students and placement teams manage the end-to-end campus placement lifecycle: extracting structured requirements from recruitment notification PDFs, evaluating eligibility deterministically, generating personalized interview preparation plans, ranking opportunities by priority, scheduling study sessions around Google Calendar availability, and enforcing Google Sign-In authentication with Role-Based Access Control (RBAC).

---

## Problem Statement

College placement seasons flood students with unstructured PDF notifications, varying CGPA/batch cutoffs, overlapping deadlines, and tight interview prep windows. Students often miss eligibility details, struggle to prioritize skill gaps, and manually juggle study schedules. CampusDrive AI automates the workflow while keeping the user in control of every external action and isolating student data behind authenticated sessions.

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
- **Google OAuth 2.0 (Separate from Sign-In):** Authorization Code flow requesting least-privilege Calendar scopes (`calendar.events` and `calendar.freebusy`), protected by HMAC-SHA256 signed one-time `OAuthStateNonce` replay protection.
- **Encrypted Token Storage:** Access and refresh tokens encrypted at rest using `Fernet` (`TOKEN_ENCRYPTION_KEY`) with automatic refresh before expiry.
- **FreeBusy Availability:** Queries busy intervals only (never personal event titles, descriptions, or attendees) and converts slots using the student's IANA timezone.
- **Approval-Gated Event Creation:** Proposes study slots avoiding busy blocks and past dates (`pending_approval`), requires explicit user confirmation before calling `events.insert`, uses deterministic SHA-256 base32hex event IDs for `409 Conflict` / timeout recovery, supports individual rejection, and prevents duplicate event creation.

### Milestone 5 — Smart Recruitment Priority Engine
- **Deterministic Scoring (`0–100`):** Computes explainable priority scores on the backend from three factors: eligibility status, application deadline urgency, and remaining preparation workload.
- **Priority Categories:** Classifies opportunities into `High`, `Medium`, `Low`, `Needs Evaluation`, `Ineligible`, and `Expired`, selecting the highest actionable opportunity as `top_recommendation`.
- **Explainable Recommendations:** Returns human-readable `reasons`, `missing_info`, task completion counts, and a concrete `recommended_action` in the Dashboard and Recruitment views.

### Milestone 6 — Authentication, Google Login & RBAC
- **Google Sign-In Authentication:** Verifies Google Identity Services (GIS) ID tokens server-side (`google-auth`) for signature, issuer, audience, expiry, and `email_verified === true`. Automatically registers users on first sign-in without local passwords.
- **Google Sign-In vs. Google Calendar OAuth:** Google Sign-In uses OpenID Connect identity tokens (`openid email profile`) solely for user authentication and session creation. Google Calendar OAuth remains a separate, optional integration keyed per `student_id` for Calendar scopes (`calendar.events`, `calendar.freebusy`).
- **Exact Admin Allowlisting:** Normalized emails matching `ADMIN_EMAIL` (default `2315049@nec.edu.in`) receive `ADMIN`; all other verified Google accounts receive `USER`. Roles are assigned exclusively by the backend.
- **Server-Side Sessions & Secure Cookies:** Stores only SHA-256 hashes of opaque 32-byte session tokens in `user_sessions`. Issues an `HttpOnly`, `SameSite=Lax` session cookie (`cdai_session`) and a readable `SameSite=Lax` CSRF cookie (`cdai_csrf`) with `Secure=True` in production.
- **CSRF & Origin Protection:** State-changing authenticated requests validate `Origin`/`Referer` and require `X-CSRF-Token` matching both the CSRF cookie and the server-side session token via constant-time comparison.
- **RBAC & Student Ownership:** Enforces student ownership on profiles, tasks, agent executions, approvals, priority recommendations, and Google Calendar integrations. Neither `USER` nor `ADMIN` can access another student's private Calendar credentials, proposals, or individual priority recommendations.
- **Admin Dashboard & User Listing:** Provides `ADMIN`-only campus-wide aggregate statistics (`/api/admin/overview`) and a paginated safe user list (`/api/admin/users`).

---

## Technology Stack & Architecture

- **Frontend:** React 18, Vite 6, JavaScript, Tailwind CSS v4, React Router v6, Lucide Icons, Vitest + React Testing Library
- **Backend:** Python 3.11, FastAPI, SQLAlchemy 2, SQLite, Pydantic v2, PyMuPDF, `httpx`, `cryptography` (Fernet), `google-auth`, `google-auth-oauthlib`, `google-api-python-client`, Pytest

```text
CampusDrive-AI/
  frontend/
    src/
      components/        # AppLayout, EmptyState, PageHeader, PriorityBadge, ProtectedRoute,
                         # StatCard, StatusBadge, TopRecommendationCard
      context/           # AuthContext
      pages/             # LoginPage, AdminDashboardPage, DashboardPage, StudentProfilePage,
                         # RecruitmentPage, PreparationTasksPage, CalendarPage, AgentActivityPage
      services/api.js    # Cookie-credentialed fetch wrappers with X-CSRF-Token forwarding
      tests/             # Vitest component, priority UI, calendar, and auth/RBAC tests
    package.json
    vite.config.js
  backend/
    app/
      api/               # health, auth, admin, recruitments, students, tasks, agent,
                         # dashboard, priority, calendar
      core/              # config.py (Pydantic Settings), security.py (cookies, CSRF, RBAC)
      database/          # SQLAlchemy engine, session, init_db + SQLite column migrations
      models/            # User, UserSession, Student, Recruitment, Application, PreparationTask,
                         # AgentExecution, Approval, OAuthStateNonce, GoogleOAuthToken, CalendarEventProposal
      schemas/           # Pydantic validation schemas
      services/          # auth_service, pdf_service, gemini_service, eligibility_service,
                         # agent_service, priority_service, google_oauth_service, calendar_service
    tests/               # Pytest unit, auth, RBAC, priority, calendar, and route tests
    main.py
    requirements.txt
  .env.example
  .gitignore
  README.md
```

### Key API Endpoints

- **Health & Dashboard:** `GET /api/health`, `GET /api/dashboard/summary`
- **Authentication:** `POST /api/auth/google`, `GET /api/auth/me`, `POST /api/auth/logout`
- **Admin (`ADMIN` only):** `GET /api/admin/overview`, `GET /api/admin/users`
- **Students:** `GET /api/students`, `POST /api/students`, `GET /api/students/{student_id}`, `PUT /api/students/{student_id}`
- **Recruitments:** `POST /api/recruitments/upload` (`ADMIN` only), `GET /api/recruitments`, `GET /api/recruitments/{recruitment_id}`
- **Priority Engine:** `GET /api/priority/recommendations`
- **Agent & Tasks:** `POST /api/agent/run`, `GET /api/agent/executions`, `GET /api/agent/approvals`, `POST /api/agent/approvals/{approval_id}/decision`, `GET /api/tasks`, `PATCH /api/tasks/{task_id}`
- **Google Calendar:** `GET /api/calendar/auth/url`, `GET /api/calendar/auth/callback`, `GET /api/calendar/status`, `POST /api/calendar/auth/disconnect`, `GET /api/calendar/availability`, `POST /api/calendar/propose`, `GET /api/calendar/proposals`, `GET /api/calendar/proposals/{proposal_id}`, `POST /api/calendar/proposals/{proposal_id}/approve`, `POST /api/calendar/proposals/{proposal_id}/reject`

---

## Windows PowerShell Setup

### 1. Environment Configuration

Copy `.env.example` to `.env` at the project root (or `backend\.env`):

```powershell
Copy-Item .env.example .env
```

Generate keys for `TOKEN_ENCRYPTION_KEY` (valid Fernet key) and `OAUTH_STATE_SECRET` in PowerShell:

```powershell
cd backend
.\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; import secrets; print('TOKEN_ENCRYPTION_KEY=' + Fernet.generate_key().decode()); print('OAUTH_STATE_SECRET=' + secrets.token_hex(32))"
```

Update `.env` with your own values (never commit `.env`):
- **Gemini AI:** `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.5-flash-lite`
- **Google OAuth (Sign-In & Calendar):** `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI=http://localhost:8000/api/calendar/auth/callback`
- **Calendar Security:** `TOKEN_ENCRYPTION_KEY`, `OAUTH_STATE_SECRET`
- **Authentication & Sessions:** `ADMIN_EMAIL` (exact allowlisted admin Google email), `SESSION_TTL_HOURS=24`, `AUTH_COOKIE_NAME=cdai_session`, `CSRF_COOKIE_NAME=cdai_csrf`
- **Frontend & CORS:** `FRONTEND_BASE_URL=http://localhost:5173`, `VITE_API_BASE_URL=http://localhost:8000`, `VITE_GOOGLE_CLIENT_ID=<same Google Client ID>`

> **Note for local cookie auth:** Keep both the frontend and backend URLs consistently on `localhost` (e.g., `http://localhost:5173` and `http://localhost:8000`) so `SameSite=Lax` cookies are sent reliably.

### 2. Google Cloud Configuration

1. In Google Cloud Console, create an **OAuth 2.0 Client ID** (Application type: **Web application**).
2. **For Google Sign-In:** Add `http://localhost:5173` to **Authorized JavaScript origins** and set `VITE_GOOGLE_CLIENT_ID` (never expose `GOOGLE_CLIENT_SECRET` to the frontend).
3. **For Google Calendar OAuth:** Enable the **Google Calendar API**, configure the OAuth Consent Screen with least-privilege scopes (`https://www.googleapis.com/auth/calendar.events` and `https://www.googleapis.com/auth/calendar.freebusy`), and add `http://localhost:8000/api/calendar/auth/callback` to **Authorized redirect URIs**.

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
uvicorn main:app --reload --host localhost --port 8000
```

### Start the Frontend (Port 5173)

```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173` in your browser.

---

## Testing Commands & Verified Results

### Backend Tests (Pytest)

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v
```

- **Latest verified result:** **97 passed, 0 failed** (covers auth service, auth routes, RBAC/IDOR/CSRF integration, priority service & routes, calendar models/services/routes, Google OAuth service, agent workflows, recruitments, health, and ORM models).

### Frontend Tests (Vitest) & Production Build

```powershell
cd frontend
npm test
npm run build
```

- **Latest verified test result:** **3 test files passed, 32 tests passed, 0 failed** (`AuthRBAC.test.jsx`: 9, `PriorityUI.test.jsx`: 16, `CalendarPage.test.jsx`: 7).
- **Latest verified production build:** `vite build` succeeded cleanly.

---

## Security & Privacy Design

- **Google Identity Verification & Allowlisting:** ID tokens are verified server-side via `google-auth`; `ADMIN` is assigned exclusively to the exact `ADMIN_EMAIL` match, and client-supplied roles are ignored.
- **Session & CSRF Defense:** Session tokens are stored only as SHA-256 hashes in SQLite; cookies are `HttpOnly` + `SameSite=Lax`, paired with `X-CSRF-Token` double-submit and `Origin` validation on mutating routes.
- **Data Ownership & Calendar Isolation:** All student-scoped resources (including Calendar OAuth tokens, availability, proposals, tasks, agent executions, approvals, and individual priority recommendations) enforce strict `Student.user_id == current_user.id` ownership checks.
- **Prompt Injection Defense:** PDF text and recruitment descriptions are wrapped in untrusted-data delimiters (`<UNTRUSTED_PDF_TEXT>`, `<UNTRUSTED_RECRUITMENT_DATA>`); Gemini never receives tool definitions or execution authority.
- **Deterministic Eligibility & Priority:** Eligibility decisions and priority scores are computed deterministically in Python, never delegated to an LLM.
- **Human-in-the-Loop Gate:** No Google Calendar event is created until the owning student explicitly approves the proposal.

---

## Current Limitations

- **No OCR for Scanned PDFs:** Scanned or image-only PDFs without an embedded text layer are rejected (`422`).
- **Notification PDFs Only:** PDF extraction targets campus recruitment notifications, not student resume PDFs.
- **No Automatic External Job Applications:** Automated job application submission and Gmail integration are not implemented.
- **Live Google Sign-In Configuration Required:** Live browser authentication and Google Calendar sync require valid Google Cloud OAuth credentials in `.env` / `frontend/.env`.
- **Legacy Unlinked Records:** Pre-existing unclaimed `Student` records (`user_id = NULL`) and legacy `AgentExecution`/`Approval` rows (`student_id = NULL`) remain inaccessible to ordinary `USER` accounts until safely linked by matching verified email.
- **Mocked External Integrations in Automated Tests:** The final automated regression suite (97 backend + 32 frontend tests) uses mocked Google Identity, Google Calendar, and Gemini responses rather than live external API calls.
