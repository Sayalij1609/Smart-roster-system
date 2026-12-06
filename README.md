# Smart Roster Management System

Full-stack workforce scheduling, validation, master-data, and operational readiness platform built with **FastAPI**, **PostgreSQL**, **SQLAlchemy**, **React 19**, **Vite**, and **Tailwind CSS v4**.

---

## Implemented Modules

| Domain | Modules Covered | Location |
| --- | --- | --- |
| **Dashboard & Roster Lifecycle** | Operations summary, coverage & shortage breakdowns, roster selection (`Draft`, `Pending Pod Approval`, `Pending Ops Approval`, `Approved`, `Published`, `Finalised`, `Archived`), lifecycle transitions | `/` ([DashboardPage.jsx](frontend/src/pages/DashboardPage.jsx)) |
| **Roster Management & Enhancements** | Draft creation, filtered entry listing, one-click monthly auto-generation & commit (`POST /api/rosters/{roster_id}/generate`) with strict/fair-rotating weekly offs & preference weights, manual Add/Edit/Delete entries, CSV / Excel (`.xlsx`) / Google Sheets TSV exports, Backup Staff Finder, Plan & Strategy Comparison, Pod Lead & Ops Manager Approval Workflow, Emergency Published Amendments | `/roster-management` ([RosterManagementPage.jsx](frontend/src/pages/RosterManagementPage.jsx)) |
| **Roster Validation & Conflict Explainer** | Deliberate Daily & Monthly validation runs, `ERROR` vs `WARNING` conflict inspection, rule-based/AI root-cause conflict diagnostics & backup remediation advisor | `/roster-validation` ([RosterValidationPage.jsx](frontend/src/pages/RosterValidationPage.jsx)) |
| **Audit History & Notifications** | Paginated `roster_entry_audit` explorer with JSONB snapshots + live Header Bell notification feed for published roster changes and approvals | `/audit-history` ([AuditHistoryPage.jsx](frontend/src/pages/AuditHistoryPage.jsx)) |
| **Workforce & Availability** | Employees CRUD + Assignments detail view, Weekday Availability & Weekly Offs + Fair Weekly-Off Balancer, Soft Scheduling Preferences, Leave approval workflow with automatic Draft slot regeneration, Comp-Off tracking | `/employees` ([EmployeesPage.jsx](frontend/src/pages/EmployeesPage.jsx)) |
| **Master & Operational Setup** | Dynamic Brands, Processes, Pods, Employee Assignments, Public Holiday Calendars / Holidays / Brand Calendar Links, Process Staffing Rules | `/masters` ([MastersPage.jsx](frontend/src/pages/MastersPage.jsx)) |

---

## Architecture & Tech Stack

- **Backend**: Python 3.12, FastAPI, Pydantic v2 (`extra="forbid"` strict request contracts), SQLAlchemy 2.0 Core/ORM raw parameterized SQL, PostgreSQL advisory locks & row `FOR UPDATE` locking.
- **Frontend**: React 19, React Router v7, Axios, Lucide icons, Vite 8, Tailwind CSS v4, `oxlint`.
- **Database**: 18-table PostgreSQL relational schema (`employees`, `brands`, `processes`, `pods`, `employee_assignments`, `employee_availability`, `leaves`, `comp_offs`, `holiday_calendars`, `public_holidays`, `holiday_calendar_brands`, `process_rules`, `process_day_rules`, `rosters`, `roster_entries`, `roster_entry_audit`, `roster_validation_runs`, `roster_conflicts`).

---

## Prerequisites

- **Python** 3.11+ (tested with Python 3.12)
- **Node.js** 20+ and **npm**
- **PostgreSQL** 15+ database pre-initialized with the 18-table Smart Roster schema

---

## Local Setup & Startup Instructions

### 1. Clone & Configure Environment Variables

Never commit real `.env` files, database passwords, or tokens. Copy the tracked templates:

#### Backend (`backend/.env`)

Create `backend/.env` from [`backend/.env.example`](backend/.env.example):

```env
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/smart_roster_db
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

- `DATABASE_URL` (**required**): PostgreSQL connection URI. `postgres://` URIs are automatically normalized to `postgresql://`.
- `CORS_ORIGINS` (optional, defaults to `http://localhost:5173,http://127.0.0.1:5173`): Comma-separated allowed frontend origins.

#### Frontend (`frontend/.env`)

Create `frontend/.env` from [`frontend/.env.example`](frontend/.env.example):

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
```

- `VITE_API_BASE_URL` (optional in local dev, defaults to `http://127.0.0.1:8000`): Base URL of the FastAPI server without a trailing slash.

---

### 2. Backend Installation & Startup

```bash
cd backend
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# macOS/Linux:
# source venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify backend connectivity:
- API docs: `http://127.0.0.1:8000/docs`
- Health / DB check: `GET http://127.0.0.1:8000/test-db`

---

### 3. Frontend Installation & Startup

```bash
cd frontend
npm install
npm run dev
```

Open the application at `http://127.0.0.1:5173/`.

---

## Verification Commands

### Backend Unit & Integration Suite

Run from project root (ensure PostgreSQL is running and `backend/.env` points to your local test/dev DB — all tests execute inside PostgreSQL savepoints/transactions or clean up synthetic test data):

```bash
backend\venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```

### Frontend Lint & Production Build

```bash
npm --prefix frontend run lint
npm --prefix frontend run build
```

---

## Deployment Guide

### Backend Deployment (Render / Railway)

1. Provision a managed **PostgreSQL** database and apply the 18-table schema.
2. Create a Web Service rooted at `/backend` (or run from repo root pointing to `backend`):
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
3. Configure Environment Variables in your host dashboard:
   - `DATABASE_URL`: Managed PostgreSQL connection URL (TLS `?sslmode=require` recommended in production).
   - `CORS_ORIGINS`: Exact production Vercel URL(s), comma-separated (e.g., `https://smart-roster.vercel.app`).

### Frontend Deployment (Vercel)

1. Import the repository into Vercel and set the **Root Directory** to `frontend`.
2. Build settings (auto-detected by Vite):
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
3. [`frontend/vercel.json`](frontend/vercel.json) is included so SPA client-side routes (`/roster-management`, `/roster-validation`, `/employees`, `/masters`, `/audit-history`) rewrite cleanly to `/index.html`.
4. Set Vercel Environment Variable:
   - `VITE_API_BASE_URL`: Your HTTPS backend URL (e.g., `https://smart-roster-api.onrender.com`), with no trailing slash.

---

## Security Notes & Current Known Scope

- **Authentication / RBAC**: Database login/session authentication is not enforced yet (single-workspace admin mode with named actor/reviewer attribution on approvals and audit logs). Before public internet exposure, add authentication middleware (OAuth/JWT) in front of the API and UI.
- **Extended Schema Tables**: On startup (`backend/app/main.py`), `ensure_extended_schema()` idempotently creates `employee_preferences`, `roster_approvals`, and `roster_notifications`, and widens `rosters.check_roster_status` to support multi-stage approvals while keeping direct `Draft -> Published -> Finalised` transitions working.
- **Google Sheets & Optional AI Diagnostics**:
  - Exports generate UTF-8 CSV and native multi-sheet Excel (`.xlsx`) downloads, plus one-click TSV clipboard copy (`GET /api/rosters/{roster_id}/export?format=tsv`) for instant paste or CSV import into Google Sheets without OAuth setup. Direct unattended push to Google Drive/Sheets would require Google Workspace OAuth credentials.
  - Conflict explanations (`GET /api/roster/conflicts/{conflict_id}/explain` & `POST /api/roster/validation/{validation_id}/explain`) run deterministically offline via the rule diagnostic & backup engine, with automatic LLM narrative enrichment when `GROQ_API_KEY` (default `GROQ_MODEL=llama-3.3-70b-versatile`) or `GEMINI_API_KEY` is configured in `backend/.env`.
