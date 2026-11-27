# Backend - Smart Calendar AI (FastAPI)

```
backend/
├── app/
│   ├── main.py            FastAPI app: CORS, routers, reminder scheduler, /health
│   ├── config.py          settings from environment variables (.env); per-mode storage limits
│   ├── db.py              Supabase clients; ModeDB = the student / teacher / general schema; bucket per mode
│   ├── auth.py            verifies the Supabase token, loads the saved role, require_role(...)
│   ├── schemas.py         request bodies (validated with pydantic)
│   ├── data.py            business logic shared by the API and the AI agent (events, planner, absentees ...)
│   ├── routers/
│   │   ├── calendar.py    events, tasks, free slots, missed events, holidays
│   │   ├── roles.py       student: subjects + attendance | teacher: classes + absentees + report
│   │   ├── personal.py    profile, diary, bills, files (signed upload/download), notifications, email, theme
│   │   └── agent.py       POST /chat - the AI agent with tools
│   ├── services/          pure logic (no database): conflicts, planner, absentees, holidays, reminders
│   ├── scheduler.py       every minute: due reminders -> in-app notification + email
│   └── mailer.py          SMTP email sender
├── tests/                 unit tests + end-to-end check with a fake database
├── requirements.txt, .env.example, Dockerfile
```

## Run
```bash
python -m venv .venv
.venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # Mac/Linux: cp .env.example .env   then fill in your keys
uvicorn app.main:app --reload
```
Open <http://127.0.0.1:8000/docs> to try every endpoint. Run the database SQL first (`../database/supabase/schema_all.sql`).

Keys in `.env`: `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` (secret!), optional `ANTHROPIC_API_KEY`
(AI agent) and `SMTP_*` (email reminders).

## Tests
```bash
python -m unittest discover -s tests -t . -v     # pure logic
python tests/run_data_flow_check.py              # data.py, storage limits and scheduler against an in-memory fake database
```

## Notes
* Each mode (student / teacher / general) has its own database schema and storage bucket; the backend opens the right
  one from the user's saved role. Teacher-only and student-only routes use `require_role`.
* Run **one** worker (the reminder scheduler lives in the server process).
* Not run against a real Supabase project, SMTP server or the Anthropic API here - they need your keys.
