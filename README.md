# Smart Roster Management System

Full-stack workforce scheduling, automated roster generation, validation, approval workflow, and operational planning platform built with **FastAPI**, **PostgreSQL**, **SQLAlchemy**, **React 19**, **Vite**, and **Tailwind CSS v4**.

---

## Table of Contents

1. [System Overview & Implemented Modules](#system-overview--implemented-modules)
2. [Project Structure](#project-structure)
3. [Complete System Architecture & Entity-Relationship Model](#complete-system-architecture--entity-relationship-model)
4. [Scheduling & Roster Generation Algorithm](#scheduling--roster-generation-algorithm)
5. [Database Generation & Schema Initialization](#database-generation--schema-initialization)
6. [Local Setup & Startup Instructions](#local-setup--startup-instructions)
7. [Verification Commands](#verification-commands)
8. [Deployment Guide (Render / Railway + Vercel)](#deployment-guide-render--railway--vercel)
9. [Security Notes & Scope](#security-notes--scope)
10. [Tell Us How You Think](#8-tell-us-how-you-think)
11. [Future Roadmap: Multi-Agent Orchestration & RAG System](#future-roadmap-multi-agent-orchestration--rag-system)

---

## System Overview & Implemented Modules

| Area | Capabilities | Route / Page |
| --- | --- | --- |
| **Home & Interactive System Guide** | Standalone landing overview, first-time beginner data setup checklist, 3-phase roster creation handbook, lifecycle reference, and interactive 6-stage scheduling algorithm flow diagram | `/` ([HomePage.jsx](frontend/src/pages/HomePage.jsx)) |
| **Operations Dashboard** | Monthly staffing KPIs, process-level fill breakdowns, expandable daily staffing tables, `AI Explain Roster` plain-language summary modal | `/dashboard` ([DashboardPage.jsx](frontend/src/pages/DashboardPage.jsx)) |
| **Roster Management & Auto-Generation** | Draft roster creation, filtered entry pagination, one-click monthly preview & atomic generation (`POST /api/rosters/{roster_id}/generate`), Strict vs Fair-Rotating weekly offs, preference weighting, manual Add/Edit/Delete with inline ranked backups, Backup Finder, 3-way Plan/Strategy Comparison, Weekly-Off Equity report, two-tier Pod Lead -> Ops Manager approvals, audited Published amendments, CSV / Excel (`.xlsx`) / Google Sheets clipboard export | `/roster-management` ([RosterManagementPage.jsx](frontend/src/pages/RosterManagementPage.jsx)) |
| **Roster Validation & AI Conflict Advisor** | Deliberate Daily & Monthly validation runs, `ERROR` vs `WARNING` conflict breakdown, plain-English `In Simple Words / Why It Matters / What to Do Next` explanations (Groq AI when configured + offline deterministic fallback) with ranked backup replacements | `/roster-validation` ([RosterValidationPage.jsx](frontend/src/pages/RosterValidationPage.jsx)) |
| **Audit History & Notifications** | Chronological `CREATE` / `UPDATE` / `DELETE` audit snapshot explorer + live Header Bell notification feed for published schedule changes, conflicts, and approvals | `/audit-history` ([AuditHistoryPage.jsx](frontend/src/pages/AuditHistoryPage.jsx)) |
| **Workforce & Time Off** | Employees CRUD + assignment inspection, Weekday Availability & Weekly Offs + team round-robin Weekly Off Balancer, Employee Scheduling Preferences, Leave approvals with automatic Draft slot reconciliation, Comp-Off tracking | `/employees` ([EmployeesPage.jsx](frontend/src/pages/EmployeesPage.jsx)) |
| **Master & Operational Setup** | Dynamic Brands, Processes, Pods, Employee Assignments, Public Holiday Calendars / Holidays / Brand Calendar Links, and Process Staffing Rules | `/masters` ([MastersPage.jsx](frontend/src/pages/MastersPage.jsx)) |

---

## Project Structure

```text
smart-roster-system/
├── README.md
├── backend/
│   ├── app/
│   │   ├── database.py                 # SQLAlchemy engine & session setup
│   │   ├── main.py                     # FastAPI app, CORS, router mounting & startup checks
│   │   ├── routes/                     # REST endpoints (auth, master, operational, roster, enhancements)
│   │   ├── services/                   # Auth rules, scheduling, validation, master/op logic & extended schema
│   │   └── utils/                      # Export serializers (CSV, TSV, multi-sheet .xlsx)
│   ├── database/
│   │   └── schema.sql                  # Idempotent 21-table PostgreSQL DDL
│   ├── tests/                          # Unit & integration test suites
│   ├── init_db.py                      # One-command DB schema initializer (--seed supported)
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    ├── src/
    │   ├── components/
    │   │   ├── common/                 # Shared plain-language AI narrative helpers
    │   │   ├── dashboard/              # KPI cards, controls & daily/process breakdown tables
    │   │   ├── home/                   # Beginner guide, capabilities & algorithm flow diagram
    │   │   ├── master/                 # Shared master-data modal & list components
    │   │   ├── operational/            # Availability, preferences, leaves, comp-offs & rules tabs
    │   │   ├── roster/                 # Generation, comparison, backups, equity & entry modals
    │   │   ├── validation/             # Validation triggers, conflicts & AI diagnostics panel
    │   │   ├── Header.jsx
    │   │   └── Sidebar.jsx
    │   ├── context/                    # Operations Manager authentication session context
    │   ├── hooks/                      # Auth & reusable data fetching/mutation hooks
    │   ├── layouts/                    # DashboardLayout shell
    │   ├── pages/                      # Route pages (Home, Login, Dashboard, Roster, Validation, Audit, Employees, Masters)
    │   ├── routes/                     # AppRoutes, ProtectedOpsRoute guard & sidebar config
    │   ├── services/                   # Axios API client (bearer token interceptor) & domain services
    │   └── utils/                      # Date, formatting & validation helpers
    ├── index.html
    ├── package.json
    ├── vercel.json
    └── .env.example
```

---

## Complete System Architecture & Entity-Relationship Model

### High-Level Architecture Diagram

```mermaid
flowchart LR
    User["Operations Planner / Lead"] -->|"Browser (HTTPS)"| SPA["React 19 + Vite SPA\n(Tailwind CSS v4, Axios)"]
    SPA -->|"REST / JSON\nVITE_API_BASE_URL"| API["FastAPI Backend\n(Pydantic v2 Strict Contracts)"]

    subgraph Services["Backend Service Layer (SQLAlchemy Core + Parameterized SQL)"]
        MS["master_data_service\n(Brands, Processes, Pods, Employees, Assignments)"]
        OS["operational_setup_service\n(Availability, Leaves, Comp-Offs, Holidays, Rules)"]
        RS["roster_service\n(Eligibility, Bipartite Matching, Generation, Validation, Export)"]
        ES["roster_enhancements_service\n(Backups, Comparisons, Approvals, Preferences, Auto-Heal, AI Insights)"]
        XD["extended_schema\n(Idempotent Startup Migrations)"]
    end

    API --> MS
    API --> OS
    API --> RS
    API --> ES
    API -->|"Startup DDL Guard"| XD

    MS --> PG[("PostgreSQL Database\n(18 Core Tables + 3 Extended Tables\nAdvisory Locks & Savepoints)")]
    OS --> PG
    RS --> PG
    ES --> PG
    XD --> PG

    ES -.->|"Optional Plain-English Narrative\n(GROQ_API_KEY / GEMINI_API_KEY)"| LLM["Groq / Gemini Cloud API\n(Deterministic Rule Fallback Offline)"]
```

### Entity-Relationship Model (21 PostgreSQL Tables)

```mermaid
erDiagram
    pods ||--o{ employees : groups
    brands ||--o{ processes : owns
    brands ||--o{ holiday_calendar_brands : links
    holiday_calendars ||--o{ holiday_calendar_brands : maps
    holiday_calendars ||--o{ public_holidays : contains

    employees ||--o{ employee_assignments : holds
    brands ||--o{ employee_assignments : scopes
    processes ||--o{ employee_assignments : qualifies

    employees ||--o{ employee_availability : defines_weekdays
    employees ||--o| employee_preferences : prefers
    processes ||--o{ employee_preferences : favored_queue
    employees ||--o{ leaves : requests
    employees ||--o{ comp_offs : earns

    processes ||--o{ process_rules : configures
    process_rules ||--o{ process_day_rules : defines_weekday_min_staff

    rosters ||--o{ roster_entries : schedules
    employees ||--o{ roster_entries : assigned_to
    employee_assignments ||--o{ roster_entries : uses_assignment

    rosters ||--o{ roster_validation_runs : audited_by
    roster_validation_runs ||--o{ roster_conflicts : flags
    roster_entries ||--o{ roster_conflicts : references

    rosters ||--o{ roster_entry_audit : tracks
    rosters ||--o{ roster_approvals : reviews
    rosters ||--o{ roster_notifications : emits
```

### Technology, Concurrency & Schema Design

- **Frontend**: React 19, React Router v7, Axios ([`frontend/src/services/api.js`](frontend/src/services/api.js)), Lucide React icons, Vite 8, Tailwind CSS v4, and `oxlint`.
  - Standalone **Home & System Guide** landing page (`/`) sits outside `DashboardLayout` so first-time users see the setup checklist, roster creation guide, and algorithm pipeline before clicking **Open Dashboard** (`/dashboard`) into the sidebar workspace.
- **Backend**: Python 3.12, FastAPI ([`backend/app/main.py`](backend/app/main.py)), Pydantic v2 (`extra="forbid"` strict schemas), SQLAlchemy 2.0 parameterized SQL (`text(...)`), PostgreSQL advisory locks (`_acquire_working_entry_advisory_locks`) + `FOR UPDATE` row locking + nested savepoints (`begin_nested()`), and pure-Python CSV/TSV + multi-sheet OOXML `.xlsx` serializers ([`export_utils.py`](backend/app/utils/export_utils.py)).
  - **API Routers**: [`master_data_routes.py`](backend/app/routes/master_data_routes.py), [`operational_setup_routes.py`](backend/app/routes/operational_setup_routes.py), [`enhancements_routes.py`](backend/app/routes/enhancements_routes.py) (mounted ahead of `roster_router` / `rosters_router`), and [`roster_routes.py`](backend/app/routes/roster_routes.py).
- **Relational Integrity Highlights (Verified Against Schema)**:
  - Composite unique key `processes(process_id, brand_id)` enforced by `employee_assignments(process_id, brand_id)` FK (`fk_assignment_process_brand`), guaranteeing an assignment can never pair a queue with the wrong brand.
  - Unique assignment slot guard `roster_entries(roster_id, assignment_id, roster_date)` plus application advisory locking preventing double `'Working'` shifts on the same date.
  - Immutable `roster_entry_audit` check constraints enforcing `old_values`/`new_values` integrity per `CREATE`/`UPDATE`/`DELETE` action.
  - Idempotent startup guard `ensure_extended_schema()` in [`extended_schema.py`](backend/app/services/extended_schema.py) ensuring `employee_preferences`, `roster_approvals`, `roster_notifications`, and widened `rosters.check_roster_status`.

---

## Scheduling & Roster Generation Algorithm

The monthly scheduling engine (`generate_monthly_roster` and `commit_generated_monthly_roster` in [`roster_service.py`](backend/app/services/roster_service.py), extended by policy options in [`roster_enhancements_service.py`](backend/app/services/roster_enhancements_service.py)) transforms business rules into fair schedules in six deterministic stages:

```mermaid
flowchart TD
    S1["1. Draft & Empty Guard\nVerify Draft status & 0 existing entries"] --> S2["2. Daily Demand Scan (Day 1..31)\nRead active processes, effective process_rules,\noperating weekdays & minimum_staff"]
    S2 --> S3["3. 7 Eligibility Safety Gates\nActive Employee · Active Brand+Process Assignment\nOperational Weekday · Available Day · No Leave\nNo Comp-Off · Max 1 Working Shift/Day"]
    S3 --> S4["4. Fairness Key + Soft Policies\nRank by (Monthly Days, Streak, Last Work Date, ID)\n+ Optional Rotating Weekly Offs & Soft Preferences"]
    S4 --> S5["5. Constrained-First + Global Matching\nSort tightest flexibility gap first;\nsolve BFS Augmenting-Path bipartite matching"]
    S5 --> S6["6. Atomic Commit, Validation & Auto-Heal\nWrite Working entries + CREATE audit snapshots;\nrun Daily/Monthly checks & backup reconciliation"]
```

### Detailed Stage Behavior

1. **Draft & Empty Roster Guard (`_resolve_target_roster_id`, `_ensure_roster_has_no_entries`)**
   - Generation targets a `Draft` roster strictly for `(month, year)`. `Published`, `Finalised`, `Approved`, and `Archived` rosters return `400`.
   - If the `Draft` already holds any rows in `roster_entries`, bulk generation rejects with `409 Conflict` so manual planner edits are never silently overwritten.
2. **Daily Demand Resolution (`_get_operational_processes_for_date`, `_get_process_operating_info`)**
   - Iterates chronologically from Day 1 to the last day of `(year, month)`.
   - Keeps `Active` processes whose latest date-effective `process_rules` row covers `roster_date`, and checks `process_day_rules` for the PostgreSQL weekday (`0 = Sunday .. 6 = Saturday`). When `is_operational = True`, demand equals `minimum_staff`.
3. **7-Gate Strict Eligibility (`get_eligible_employees(..., check_mode="allocation")`)**
   - An employee enters a process's eligible pool on `roster_date` only if **all 7 gates** pass:
     1. Employee `status = 'Active'`
     2. Valid `Active` row in `employee_assignments` for `(employee_id, brand_id, process_id)` covering `roster_date`
     3. Process is operational on `roster_date`
     4. Employee's `employee_availability` weekday rule is `'Available'` (`'Weekly Off'` or missing rule excludes them)
     5. No overlapping `'Approved'` record in `leaves`
     6. No `'Approved'` record in `comp_offs` on `roster_date`
     7. Employee does not already hold another `'Working'` shift on `roster_date`
   - Public holidays (`holiday_calendars` -> `public_holidays` mapped via `holiday_calendar_brands`) are attached as informational planning context rather than force-excluding staffed queues.
   - When `weekly_off_mode = 'fair_rotating'` (`weekly_offs_per_week` `1` or `2`) is chosen, employees reaching their weekly shift target or overdue for weekend rotation are softly rested first—automatically falling back if resting them would understaff a process.
4. **Lexicographical Workload Fairness & Soft Preferences (`_calculate_employee_fairness`, `_get_employee_workload_metrics`)**
   - Candidate workload combines prior saved shifts (`Finalised > Published > Draft` strictly before `roster_date`) with in-memory `allocation_history` from earlier days of the same run.
   - Candidates rank lowest-to-highest (fairest first) by:
     1. Fewer `monthly_working_days` in the target month
     2. Fewer `consecutive_working_days` immediately preceding `roster_date`
     3. Earlier `last_working_date` (staff with zero prior shifts sort first via `date.min`)
     4. Deterministic tie-breaker `employee_id`
   - When `use_preferences = True`, matching `preferred_process_id` applies a small fairness credit while `avoid_days`, `preferred_off_days`, or exceeding `max_consecutive_days` apply soft tie penalties without turning hard requirements short-staffed.
5. **Constrained-First Ordering & Global Bipartite Matching (`_calculate_process_priority`, `_select_employees_for_process`)**
   - Processes sort ascending by `flexibility_gap = eligible_count - required_staff`, then `eligible_count`, then `process_id`.
   - Slot allocation runs **BFS augmenting paths** across the bipartite `(staffing slots <-> eligible employees)` graph, picking the fairest reachable unmatched employee per augmenting path. This re-routes multi-skilled staff out of flexible queues whenever a specialist-constrained queue would otherwise fall short.
6. **Atomic Commit, Validation & Leave Auto-Reconciliation**
   - `commit_generated_monthly_roster` persists all generated `'Working'` entries inside one database transaction (`BEGIN ... SAVEPOINT`), updates `rosters.generated_at`, and inserts `'CREATE'` JSONB snapshots into `roster_entry_audit`.
   - `validate_daily_roster` and `validate_monthly_roster` verify every entry against live rules, writing structured `ERROR` / `WARNING` rows to `roster_validation_runs` and `roster_conflicts`.
   - Approving future leaves/comp-offs or changing weekday availability invokes `reconcile_rosters_after_unavailability()`, automatically locating top fairness-scored replacements (`recommend_backup_employees`) on `Draft` rosters or alerting leads via `roster_notifications`.

### Core Generation Pseudocode

```python
def generate_monthly_roster(month, year, roster_id, weekly_off_mode, use_preferences):
    assert roster_status(roster_id) == "Draft" and count_entries(roster_id) == 0
    allocation_history = {}  # tracks earlier days in the same monthly run

    for day in range(1, days_in_month(year, month) + 1):
        d = date(year, month, day)
        open_procs = get_operational_processes(d)  # active + effective process_day_rules
        for proc in open_procs:
            proc.candidates = get_eligible_employees(proc, d, check_mode="allocation")

        # Rank every candidate deterministically from lightest to heaviest workload
        metrics = load_prior_db_and_memory_workload(d, allocation_history)
        key(emp) = (
            metrics[emp].monthly_working_days,
            metrics[emp].consecutive_working_days,
            metrics[emp].last_working_date or date.min,
            emp.id,
        )  # + optional rotating-off / soft preference weights when enabled

        # Order tightest queues first: (eligible_count - required_staff, eligible_count, proc.id)
        slots = build_prioritized_slots(open_procs, sorted_by=key)

        # Solve max-cardinality bipartite matching (slots <-> candidates) via BFS augmenting paths
        assigned = bfs_augmenting_path_matching(slots, key)
        update_in_memory_history(allocation_history, d, assigned)
```

---

## Database Generation & Schema Initialization

All 21 PostgreSQL tables, constraints, identity columns, and indexes live in [`backend/database/schema.sql`](backend/database/schema.sql) with an idempotent Python CLI runner in [`backend/init_db.py`](backend/init_db.py).

### 1. Create the Empty PostgreSQL Database

```sql
CREATE DATABASE smart_roster_db;
```

Ensure `backend/.env` sets `DATABASE_URL` pointing to `smart_roster_db` (see below).

### 2. Generate All 21 Tables (Choose Either Method)

**Option A — Python Initializer Script (Recommended, Idempotent):**

```powershell
# Create all 21 tables, constraints, and indexes safely
backend\venv\Scripts\python.exe backend\init_db.py

# Or initialize tables AND insert sample starter data (1 Pod, 1 Brand, 2 Processes, 4 Employees)
backend\venv\Scripts\python.exe backend\init_db.py --seed
```

**Option B — Direct PostgreSQL `psql` Execution:**

```bash
psql "$DATABASE_URL" -f backend/database/schema.sql
```

Both methods use `CREATE TABLE IF NOT EXISTS` and `CREATE INDEX IF NOT EXISTS`, so running them repeatedly on an existing database is safe and non-destructive.

---

## Prerequisites

- **Python** 3.11+ (tested with Python 3.12)
- **Node.js** 20+ and **npm**
- **PostgreSQL** 14+ (run `backend\init_db.py` or `backend/database/schema.sql` to create all 21 tables)

---

## Local Setup & Startup Instructions

### 1. Configure Environment Variables

Never commit real `.env` files, passwords, or API keys. Copy from the tracked templates:

#### Backend (`backend/.env`)

Create `backend/.env` from [`backend/.env.example`](backend/.env.example):

```env
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@localhost:5432/smart_roster_db
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
# Optional: plain-English conflict & roster AI narrative advisor (works offline without a key)
GROQ_API_KEY=your_groq_api_key_here
GROQ_MODEL=llama-3.3-70b-versatile
# Optional secondary AI fallback
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.0-flash
```

#### Frontend (`frontend/.env`)

Create `frontend/.env` from [`frontend/.env.example`](frontend/.env.example):

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
```

### 2. Backend Installation & Startup

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python init_db.py --seed   # initializes all 21 PostgreSQL tables + starter demo data if empty
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify backend connectivity:
- API docs: `http://127.0.0.1:8000/docs`
- Database check: `GET http://127.0.0.1:8000/test-db`

### 3. Frontend Installation & Startup

```powershell
cd frontend
npm install
npm run dev
```

Open **`http://127.0.0.1:5173/`** in your browser — you will land on the **Home & System Guide** page and can click **Open Dashboard** to enter `/dashboard`.

---

## Verification Commands

### Backend Unit & Integration Suite

```powershell
backend\venv\Scripts\python.exe -m unittest discover -s backend\tests -v
```

Targeted enhancement suite (`backend/tests/test_beyond_basics.py`):

```powershell
backend\venv\Scripts\python.exe -m unittest backend.tests.test_beyond_basics -v
```

### Frontend Lint & Production Build

```powershell
npm --prefix frontend run lint
npm --prefix frontend run build
```

---

## Deployment Guide (Render / Railway + Vercel)

### Backend Deployment (Render / Railway)

1. Provision a managed **PostgreSQL** instance and initialize all 21 tables by running `python backend/init_db.py` (or `psql "$DATABASE_URL" -f backend/database/schema.sql`). On startup, `ensure_extended_schema()` also verifies the extended workflow tables idempotently.
2. Configure the service rooted at `backend`:
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
3. Set Environment Variables:
   - `DATABASE_URL`: Managed PostgreSQL URI (`?sslmode=require` recommended)
   - `CORS_ORIGINS`: Exact production Vercel URL(s), comma-separated (e.g., `https://smart-roster.vercel.app`)
   - `GROQ_API_KEY` (optional): Enables cloud LLM plain-English diagnostics

### Frontend Deployment (Vercel)

1. Import the repository into Vercel with **Root Directory** set to `frontend`.
2. Build configuration:
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
3. [`frontend/vercel.json`](frontend/vercel.json) rewrites SPA routes (`/dashboard`, `/roster-management`, `/roster-validation`, `/employees`, `/masters`, `/audit-history`) cleanly to `/index.html`.
4. Set `VITE_API_BASE_URL` in Vercel to your HTTPS backend URL without a trailing slash.

---

## Security Notes & Scope

- **Authentication / RBAC**: Dashboard and management workspace routes (`/dashboard`, `/roster-management`, `/roster-validation`, `/employees`, `/masters`, `/audit-history`) require Operations Manager sign-in via `/login` (`POST /api/auth/login`, `GET /api/auth/me`) validated against fixed backend rules with signed HMAC-SHA256 bearer tokens ([`auth_service.py`](backend/app/services/auth_service.py), configurable via `OPS_MANAGER_USERNAME` / `OPS_MANAGER_PASSWORD` / `AUTH_SECRET_KEY`). Per-user database accounts and role-scoped endpoint RBAC (`Pod Lead`, `Operations Manager`, `Planner`) are next-phase hardening items before multi-tenant internet deployment.
- **SQL & Concurrency Safety**: All database queries use parameterized SQLAlchemy `text(...)` bindings (`extra="forbid"` Pydantic inputs), row-level `FOR UPDATE` / PostgreSQL advisory locks on concurrent writes, and nested savepoints on mutations.
- **Google Sheets & AI Fallbacks**: Spreadsheet sharing uses UTF-8 CSV, native multi-sheet OOXML `.xlsx`, and TSV clipboard export (no OAuth setup needed). AI explanations always work offline via deterministic rule diagnostics and enrich automatically when `GROQ_API_KEY` or `GEMINI_API_KEY` is configured.

---

## 8. Tell Us How You Think

### 1. How did you model employees, brands, processes, pods, and their relationships?
- **Organization Hierarchy (`brands` -> `processes`, `pods` -> `employees`)**:
  - `brands` represent client accounts or business lines; each `process` (`processes.brand_id`) belongs to one brand so queues and service targets stay scoped per client, and `holiday_calendar_brands` attaches regional `holiday_calendars` / `public_holidays` cleanly at the brand level.
  - `pods` group `employees` via a nullable `employees.pod_id` foreign key so teams can be balanced and filtered by pod without preventing onboarding of unassigned floaters.
- **Effective-Dated Skill Mapping (`employee_assignments`)**:
  - Rather than storing a single rigid column linking an employee to one process, `employee_assignments` models an effective-dated junction (`employee_id`, `brand_id`, `process_id`, `start_date`, `end_date`, `status`). This naturally represents dedicated specialists, cross-trained multi-process agents, and time-bounded transfers without losing historical accuracy.
- **Time-Varying Demand (`process_rules` -> `process_day_rules`) & Schedules (`rosters` -> `roster_entries`)**:
  - `process_rules` (`effective_from`..`effective_to`) + `process_day_rules` (`day_of_week 0..6`, `is_operational`, `minimum_staff`) allow daily headcount targets to evolve over time without mutating historical rosters.
  - `roster_entries` reference `(roster_id, employee_id, assignment_id, roster_date, schedule_status)`, binding each shift unambiguously to the exact `(brand, process)` assignment used, alongside `roster_entry_audit` JSONB snapshots.

### 2. How does your system generate a roster and determine whether it satisfies the required constraints?
- **Generation (`generate_monthly_roster`)**:
  - Validates an empty `Draft` roster for the target month/year, iterates Day 1..N, loads operational processes (`_get_operational_processes_for_date`), filters candidates through all **7 hard eligibility gates** (`Active` employee, valid `Active` assignment, operational weekday, `Available` weekday availability, no overlapping `Approved` leave, no `Approved` comp-off, and no existing `Working` shift that day), scores candidates by lexicographical fairness (`monthly_working_days`, `consecutive_working_days`, `last_working_date`, `employee_id`) + optional rotating-off / preference weights, orders processes tightest-buffer first, and resolves daily assignments via **BFS augmenting-path maximum-cardinality bipartite matching** (`_select_employees_for_process`).
- **Constraint Verification (`validate_daily_roster` / `validate_monthly_roster`)**:
  - Validation does not assume entries came from the auto-generator—it independently audits every saved entry in `roster_entries` (whether auto-generated or manually added/edited) against employee status, assignment effective dates, weekday availability, approved leaves/comp-offs, single-working-entry-per-day constraints (**`ERROR`**), and daily `minimum_staff` targets (**`WARNING`**), writing traceable results to `roster_validation_runs` and `roster_conflicts`.

### 3. How did you handle the difference between single-resource brands and brands with multiple employees?
- Because qualification lives in `employee_assignments` and daily matching runs across all active queues sorted by `_calculate_process_priority` (`flexibility_gap = eligible_count - required_staff`):
  - A **single-resource brand/process** (1 required, 1 eligible) has `flexibility_gap = 0`, placing it ahead of multi-employee flexible queues (`flexibility_gap > 0`). Even if that lone specialist is also cross-trained on a multi-employee brand, BFS augmenting paths keep them covering the single-resource brand while assigning the multi-employee queue to teammates who cannot cover the narrow brand.
  - **Multi-employee brands** benefit from workload fairness balancing and optional `fair_rotating` weekly/weekend off rotation (`_allocate_day_with_policies`), whereas `_allocate_day_with_policies` avoids resting an employee via rotation caps whenever doing so would drop below `minimum_staff`—protecting single-resource brands from unnecessary self-inflicted shortages.

### 4. What happens when an employee manages all processes for a brand but is unavailable on a required working day?
- **Hard rules are never broken silently**: If that sole employee has `Weekly Off`, lacks an `Available` weekday record, or has an `Approved` leave or comp-off on that date, `get_eligible_employees` excludes them across all processes for that brand—never forging a schedule that breaks time-off or availability compliance.
- **Explicit shortage visibility**: Those operational processes receive `assigned_staff = 0` and `shortage = minimum_staff` in the daily/monthly allocation breakdown, while other dates in the month continue generating normally.
- **Validation & Recovery Flow**:
  - `validate_daily_roster` / `validate_monthly_roster` raises advisory `WARNING` rows (`UNDERSTAFFED` / shortage conflicts) so operations leads see the exact uncovered processes and dates.
  - `recommend_backup_employees` surfaces `secondary_candidates` (active employees free on that date on *other* queues who could cover if granted a temporary `employee_assignment`), and `explain_roster_conflict` explains the exact root cause and options (temporary cross-assignment, adjusting availability/schedule manually, or revising `minimum_staff`).
  - If the unavailability occurs mid-month after generation (e.g., an emergency approved leave), `reconcile_rosters_after_unavailability` clears/updates the invalid `Draft` shift, looks for a valid backup, and emits a high-priority alert in `roster_notifications`.

### 5. How does your system handle conflicting requirements or insufficient staffing?
- The engine enforces a clear three-tier priority hierarchy: **Hard Compliance Rules > Maximum Staffing Coverage > Soft Fairness & Preferences**:
  1. **Cross-Queue Resource Conflict**: Resolved automatically by **Global Augmenting-Path Matching** so multi-skilled agents shift dynamically to avoid starving constrained queues.
  2. **Preferences vs Staffing Demand**: Soft preferences (`employee_preferences`) and rotating extra rest days (`fair_rotating`) gracefully yield whenever spare capacity runs tight, ensuring employee preferences never manufacture avoidable shortages.
  3. **True Insufficient Staffing (`eligible_count < required_staff`)**: Rather than failing the whole month or throwing an unhandled error, the scheduler allocates as many valid staff as possible without violating eligibility, reports exact shortages per day and per queue on the Dashboard & Preview modal, classifies shortages as `WARNING` rather than hard `ERROR` eligibility breaks in validation, and surfaces ranked replacement options plus secondary cross-trained candidates.

### 6. Which parts of the process did you automate, and which did you leave under human control? Why?
- **Automated**: Combinatorial day-by-day allocation across the month, fairness tie-breaking and consecutive-day streak tracking, global augmenting-path conflict swapping, leave/comp-off/availability compliance checking, backup candidate scoring (`0–100`), post-approval leave slot reconciliation, immutable audit snapshots, spreadsheet export formatting, and plain-English conflict summarization. These tasks are tedious, error-prone by hand, and benefit from exact deterministic math.
- **Human-Controlled**: Defining organizational capacity (`minimum_staff`, assignments, weekly rest contracts), approving or rejecting Leaves and Comp-Offs, selecting which scheduling strategy fits team goals (`Compare Plans`), making manual exceptions (`Add/Edit/Delete` and `Amend` on Published shifts with mandatory reasons), publishing despite advisory staffing warnings, and executing **Pod Lead -> Operations Manager approvals and Finalisation**. Scheduling affects employee wellbeing, fairness perception, and client SLAs—so software optimizes and flags risks while accountable managers make policy and sign-off calls.

### 7. If the company doubled its team and brand count, what would you change about your solution?
- **1. Batch Preloading + Partitioned Matching**: Today `generate_monthly_roster` executes per-day eligibility queries inside the `1..31` day loop (~hundreds of round-trips per preview). I would preload the month's active assignments, availability, leaves, comp-offs, and prior-month shift history in ~5 bulk queries once per run, and partition independent brand/pod connected components before running bipartite matching so larger graphs break into fast independent sub-problems.
- **2. Asynchronous Background Generation & Caching**: Offload multi-strategy simulations (`compare_monthly_allocation_strategies`) and large `.xlsx` exports to background worker tasks with progress polling (`202 Accepted` + job ID) so API workers stay responsive under concurrent planners.
- **3. Role-Scoped Auth, Brand/Pod Tenancy & Query Indexing**: Enforce JWT + RBAC scoped to Brands/Pods, move Dashboard/Management dropdown lookups from loading `page_size=200` lists to server-side searchable/paginated endpoints with composite indexes on `(roster_id, roster_date, schedule_status)` and `(employee_id, roster_date)`, and code-split React routes (`React.lazy`) to cut frontend bundle size.

### 8. If you had one additional week to work on this, what would you improve first?
1. **Authentication & Role-Based Access Control (Priority #1)**: Replace open workspace mode and free-text `reviewer_name`/`changed_by` attribution with authenticated accounts (`Planner`, `Pod Lead`, `Operations Manager`, `Employee` self-service) so approval stages and published amendments enforce cryptographic actor identity.
2. **Monthly Bulk Preload Engine + Isolated Integration Test Fixtures**: Refactor `generate_monthly_roster` to preload eligibility lookups in memory once per month (cutting preview/simulation latency sharply) and isolate all live-DB seeded integration tests inside self-contained rollback fixtures (eliminating seed-state sensitivity in tests such as `test_17_seeded_database_allocation_on_2027_01_04`).
3. **Interactive Calendar Matrix Grid & Route Code-Splitting**: Add a visual Employee-by-Date calendar matrix alongside the paginated table for drag-and-drop backup swaps, plus Vite dynamic chunk splitting (`manualChunks` / `React.lazy`) to shrink initial JS load size below 500 kB.

---

## Future Roadmap: Multi-Agent Orchestration & RAG System

To evolve Smart Roster from single-step deterministic scheduling + LLM conflict explanation into an intelligent, policy-aware operations copilot, the planned v2 architecture introduces **Multi-Agent Orchestration** paired with **Retrieval-Augmented Generation (RAG)**:

### Planned Multi-Agent + RAG Architecture

```mermaid
flowchart TB
    Manager["Operations Manager\n(Natural-Language Goal or Incident)"] --> Sup["Supervisor / Coordinator Agent\n(Task Decomposition & Guardrails)"]

    Sup --> PlanAgent["Scheduling & Fairness Agent\n(Strategy Simulation & Swap Proposals)"]
    Sup --> HealAgent["Leave & Recovery Agent\n(Real-Time Unavailability Impact & Backups)"]
    Sup --> AuditAgent["Compliance & Validation Agent\n(Rules, Streaks & SLA Checks)"]
    Sup --> RagAgent["Policy & Precedent RAG Agent\n(Grounded Retrieval & Plain-English Synthesis)"]

    RagAgent -->|"Hybrid Vector + SQL Search"| VectorDB[("pgvector Knowledge Store\nHR Shift Policies · Brand SLAs\nPast Audit & Conflict Precedents")]
    PlanAgent --> CoreAPI["Existing Deterministic Roster Engine\n(7 Safety Gates + BFS Bipartite Matching)"]
    HealAgent --> CoreAPI
    AuditAgent --> CoreAPI

    PlanAgent --> Proposal["Draft Action Proposal\n(Cited Policy + Diff Impact Preview)"]
    HealAgent --> Proposal
    AuditAgent --> Proposal
    Proposal -->|"Human-in-the-Loop Approval Required"| Manager
```

### 1. Multi-Agent Responsibilities

- **Supervisor / Coordinator Agent**: Translates natural-language operations requests (for example, *"Re-balance January weekends for Core Operations Pod while keeping Claims SLA at 100%"*) into structured tool calls, coordinates worker agents, and synthesizes a clear summary.
- **Scheduling & Fairness Agent**: Calls `compare_monthly_allocation_strategies`, `get_weekly_off_equity_report`, and the core deterministic matcher to evaluate alternative roster plans without ever mutating `Published` schedules directly.
- **Leave & Auto-Healing Recovery Agent**: Monitors approved leaves, comp-offs, and availability changes, simulates multi-day ripple effects, and pre-stages ranked replacement chains across affected pods/queues.
- **Compliance & Validation Agent**: Audits proposed swaps against all 7 hard eligibility constraints, brand operating windows, consecutive-day fatigue limits, and company labor rules before presenting proposals to leads.
- **Plain-Language Advisor Agent**: Converts multi-agent diagnostics into non-technical manager briefings (`In Simple Words`, `Why It Matters`, `What to Do Next`) backed strictly by verified database metrics and retrieved policy documents.

### 2. RAG (Retrieval-Augmented Generation) Layer on `pgvector`

Rather than relying purely on static prompts or numerical conflict rows, adding a PostgreSQL **`pgvector`** embedding store beside the existing 21 relational tables enables grounded answers across unstructured operational knowledge:

- **Indexed Knowledge Sources**:
  - **HR & Labor Policy Documents**: Shift rotation policies, overtime/fatigue limits, holiday compensation rules, and union/client compliance clauses (PDF / Markdown chunks).
  - **Brand-Specific SLA Playbooks**: Minimum staffing buffers, escalation rules, and preferred backup priority rules per client brand.
  - **Historical Operational Memory**: Manager approval comments (`roster_approvals.comments`), published emergency amendment reasons (`roster_entry_audit`, `roster_notifications`), and resolved validation conflict notes (`roster_conflicts`).
- **Retrieval & Grounding Pipeline**:
  1. Embed incoming conflict context or planner question + run **hybrid retrieval** (`pgvector` cosine similarity + keyword/metadata filtering by `brand_id`, `process_id`, or `pod_id`).
  2. Supply top grounded policy excerpts + historical resolution precedents alongside real-time SQL fairness metrics into the reasoning prompt.
  3. Return **cited recommendations** (e.g., quoting the exact client SLA or past precedent showing how a similar shortage was resolved) while leaving final **Draft -> Approved -> Published** execution strictly under human Operations Manager sign-off.
