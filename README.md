# Smart Calendar AI

A role-based calendar app (Student / Teacher / General) with an AI agent and **Purva Niyojan** (future planning).

| Part | Tech | Folder |
|---|---|---|
| Frontend | HTML + CSS + JavaScript (single file) | `frontend/` |
| Backend | Python, FastAPI | `backend/` |
| Database | Supabase: **3 separate databases (schemas), one per mode**, plus Auth, Storage and Row Level Security | `database/supabase/` |

```
smart-calendar-ai/
├── frontend/
│   ├── index.html          the page - open it in a browser
│   ├── css/styles.css      all styles
│   └── js/
│       ├── app.js          the whole app (login + 3 dashboards)
│       └── api-client.js   starter code to connect the frontend to the backend
├── backend/
│   ├── app/
│   │   ├── main.py         FastAPI app (CORS, routers, reminder scheduler)
│   │   ├── auth.py         verifies the Supabase token, loads the saved role
│   │   ├── data.py         business logic used by the API and by the AI agent
│   │   ├── routers/        calendar, roles (student/teacher), personal, agent
│   │   ├── services/       pure logic: conflicts, planner, absentees, holidays, reminders
│   │   ├── scheduler.py    sends due reminders (in-app + email)
│   │   └── mailer.py       SMTP email
│   ├── tests/              unit tests + an end-to-end check with a fake database
│   ├── requirements.txt, .env.example, Dockerfile
└── database/
    ├── generate_sql.py     rebuilds the .sql files below (only needed if you edit the database design)
    └── supabase/
        ├── 00_common.sql   shared: profiles (saved role), registration trigger, holidays
        ├── 01_student.sql  STUDENT database: its own tables, security rules and bucket "student-files"
        ├── 02_teacher.sql  TEACHER database: its own tables, security rules and bucket "teacher-files"
        ├── 03_general.sql  GENERAL database: its own tables, security rules and bucket "general-files"
        ├── 04_expose.sql   lets the API see the three schemas
        └── schema_all.sql  all of the above in one file (paste this to set up everything at once)
```

## 1. Try the frontend right now (no setup)

Open `frontend/index.html` in Chrome (it loads `css/styles.css` and `js/app.js` from the same folder). On the login page click **Student / Teacher / General** under
"Presenting? Open a ready demo account". In this mode the data is saved in the browser (localStorage).

## 2. Database (Supabase): one database per mode

One Supabase project has exactly one PostgreSQL database, so the three modes are kept apart as three
**schemas** - each one is a separate database space with its own tables, its own security rules and its own
storage bucket. Student data, teacher data and general data never share a table.

| Mode | Schema | Its own tables (besides events, tasks, diary, files, reminders, notifications, focus sessions) | Storage bucket | Space per user |
|---|---|---|---|---|
| Student | `student` | subjects, attendance_records, subject_attendance_summary (view) | `student-files` (notes, certificates) | 1 GB |
| Teacher | `teacher` | classes, absent_records | `teacher-files` (notes) | 2 GB |
| General | `general` | bills | `general-files` (bill copies) | 512 MB |

Shared in `public`: `profiles` (who you are and your saved role) and the extra `holidays` table.
A user can only reach the schema of their own mode: every policy checks the saved role, and the role cannot be
changed from the app.

1. Create a project at <https://supabase.com>.
2. Open **SQL Editor -> New query**, paste all of `database/supabase/schema_all.sql` and click **Run**.
   (Or run the five files one by one in order: 00, 01, 02, 03, 04.) Run it once on a fresh project.
3. In **Project Settings -> API** copy the project URL, the `anon` key and the `service_role` key.
4. Check **Project Settings -> API -> Exposed schemas**: `student`, `teacher` and `general` should be listed
   (`04_expose.sql` sets this; add them by hand if they are missing).

**Storage:** every bucket accepts files up to **50 MB each** (the free-plan maximum). A Supabase free project has
1 GB of file storage in total, so move to a paid plan before many users upload this much; then also raise
`MAX_FILE_BYTES` in `database/generate_sql.py`, run it again and run the new SQL.

## 3. Backend (FastAPI)

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows   (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # Mac/Linux: cp .env.example .env   - then fill in the keys
uvicorn app.main:app --reload
```

* API docs (try every endpoint): <http://127.0.0.1:8000/docs>   |   health check: `/health`
* `SUPABASE_SERVICE_ROLE_KEY` is a secret. It stays in `backend/.env` - never in the frontend or on GitHub.
* AI agent (optional): put `ANTHROPIC_API_KEY` in `.env`. Without it the rest of the API still works.
* Email reminders (optional): fill the `SMTP_*` values (Gmail needs an *app password*).
  The scheduler runs inside the server process, so keep the server running and use **one** worker.

### How a request is protected
1. The frontend logs in with Supabase and sends `Authorization: Bearer <token>`.
2. `auth.py` verifies the token with Supabase, loads the saved role from `profiles` and opens **that mode's schema** (student, teacher or general).
3. Teacher-only and student-only routes use `require_role(...)`.
4. Every query runs as that user, so Row Level Security protects the data a second time.

### Main endpoints
| Area | Endpoints |
|---|---|
| Calendar | `GET/POST /events`, `PATCH/DELETE /events/{id}`, `POST /events/{id}/done`, `GET /events/missed`, `GET /events/free-slots`, `GET /holidays?year=` |
| Tasks | `GET/POST /tasks`, `PATCH/DELETE /tasks/{id}` |
| Purva Niyojan | `POST /planner/propose` (nothing is saved), `POST /planner/accept` |
| Student | `GET/POST /subjects`, `POST /subjects/{id}/attendance`, `GET /attendance/summary` |
| Teacher | `GET/POST /classes`, `POST /absentees`, `GET /absentees`, `GET /absentees/report?period=week\|month\|7\|30\|all` |
| Everyone | `GET /me`, diary, bills, files (signed upload / download URLs, checked against the per-mode space limit), notifications, email settings, theme |
| AI | `POST /chat` - the agent uses the same functions as the API, asks before deleting, and only reports "saved" after reading the row back |

Creating an event that overlaps another returns **409** with the clashing events; send `?force=true` to save anyway.

### Tests
```bash
cd backend
python -m unittest discover -s tests -t . -v      # pure logic: conflicts, planner, absentees, holidays, reminders
python tests/run_data_flow_check.py               # data.py against an in-memory fake database
```

## 4. Connect the frontend to the backend

`frontend/index.html` is the finished interface, but it still keeps its data in the browser.
`frontend/js/api-client.js` has the Supabase login and an `api()` helper that sends the token to the backend.
Connect one feature at a time (login and `/me` first, then events, tasks, subjects, absentees ...).

## What is tested and what is not
* Tested here: the calendar, planner, absentee-report, attendance, holiday, reminder and storage-limit logic (unit tests and
  the end-to-end check with a fake database), and the frontend with scripted tests.
* **Not run against a real Supabase project, a real SMTP server or the Anthropic API** - those need your own keys.
  The SQL files were checked for structure but never executed on a real PostgreSQL. Run `schema_all.sql`, start the backend
  and use `/docs` once with your project; if Supabase shows an error, fix that line first.
* The frontend is not yet wired to the backend (section 4), so email reminders only work after that step.
* Lunar festival dates (Diwali, Holi, Eid ...) are stored for 2025-2027. For other years add rows to the
  `holidays` table. Eid and Muharram can move by one day with the moon.
* Anyone can choose "Teacher" when registering (as in the prototype). For a real deployment, let an admin approve teachers.
