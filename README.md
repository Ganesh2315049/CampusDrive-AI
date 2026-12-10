# CampusDrive AI

**Autonomous Campus Recruitment Workflow Agent** — Milestone 1 Project Foundation.

CampusDrive AI helps college students manage campus recruitment workflows: tracking opportunities, evaluating eligibility, organizing preparation tasks, and logging agent activity with human-in-the-loop approvals.

## Tech Stack

- **Frontend:** React.js (Vite), JavaScript, Tailwind CSS, React Router, Lucide Icons
- **Backend:** Python, FastAPI, SQLAlchemy, SQLite, Pydantic
- **AI Configuration:** Environment-based Gemini API configuration (`GEMINI_API_KEY`, `GEMINI_MODEL`)

## Project Structure

```text
CampusDrive-AI/
  frontend/
    src/
      components/
      pages/
      services/
      App.jsx
      main.jsx
    index.html
    package.json
    vite.config.js
  backend/
    app/
      api/
      core/
      database/
      models/
      schemas/
      services/
    tests/
    main.py
    requirements.txt
  .env.example
  .gitignore
  README.md
```

## Windows PowerShell Setup

### 1. Environment Variables

From `CampusDrive-AI/`:

```powershell
Copy-Item .env.example .env
```

Edit `.env` to add your `GEMINI_API_KEY` when ready (optional for Milestone 1).

### 2. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 3. Frontend Setup

In a new PowerShell terminal from `CampusDrive-AI\frontend`:

```powershell
cd frontend
npm install
```

## Running the Application (Windows PowerShell)

### Start the Backend (Port 8000)

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Verify health endpoint:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -Method Get
```

### Start the Frontend (Port 5173)

```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173` in your browser.

## Running Backend Tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -v
```
