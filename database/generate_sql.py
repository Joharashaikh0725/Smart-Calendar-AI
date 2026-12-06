"""Builds the SQL files in database/supabase/ (run:  python generate_sql.py).

One Supabase project has ONE PostgreSQL database, so the three modes are kept apart as three
separate PostgreSQL *schemas*. Each mode has its own tables, its own security rules and its
own private storage bucket:

    student  schema + bucket "student-files"
    teacher  schema + bucket "teacher-files"
    general  schema + bucket "general-files"

Only what is truly shared stays in `public`: profiles (who the user is + their saved role)
and the optional extra `holidays` table.
You normally do NOT need to run this script: the generated .sql files are already in the zip.
Edit the templates below and run it again if you want to change the database.
"""
from pathlib import Path

OUT = Path(__file__).parent / "supabase"
MAX_FILE_BYTES = 52428800          # 50 MB per file (Supabase free plan maximum); raise it on a paid plan
MODES = {
    "student": {"title": "Student", "categories": "'Notes','Certificate'"},
    "teacher": {"title": "Teacher", "categories": "'Notes'"},
    "general": {"title": "General", "categories": "'Bill'"},
}

COMMON = """-- =====================================================================================
-- 00_common.sql - run FIRST. Shared tables that live in the `public` schema.
-- Run the files in order: 00_common, 01_student, 02_teacher, 03_general, 04_expose.
-- (Or paste schema_all.sql, which is the same thing in one file.)
-- =====================================================================================
create extension if not exists pgcrypto;

-- One row per user: who they are and the role they registered with.
create table if not exists public.profiles (
  id            uuid primary key references auth.users(id) on delete cascade,
  name          text        not null default '',
  role          text        not null default 'general' check (role in ('student','teacher','general')),
  timezone      text        not null default 'Asia/Kolkata',
  email_notify  boolean     not null default false,
  notify_email  text,
  theme         jsonb       not null default '{}'::jsonb,
  created_at    timestamptz not null default now()
);

-- The profile is created automatically when someone registers. The frontend sends name and role:
--   supabase.auth.signUp({ email, password, options: { data: { name, role } } })
create or replace function public.handle_new_user()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles (id, name, role, notify_email)
  values (new.id,
          coalesce(new.raw_user_meta_data->>'name', ''),
          case when new.raw_user_meta_data->>'role' in ('student','teacher','general')
               then new.raw_user_meta_data->>'role' else 'general' end,
          new.email);
  return new;
end $$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.handle_new_user();

-- The role of the logged-in user. Every per-mode policy uses it, so a student can never read
-- the teacher schema even if somebody calls the API directly.
create or replace function public.app_role()
returns text language sql stable security definer set search_path = public as $$
  select role from public.profiles where id = auth.uid()
$$;

alter table public.profiles enable row level security;
drop policy if exists profiles_select_own on public.profiles;
create policy profiles_select_own on public.profiles for select to authenticated using (id = auth.uid());
drop policy if exists profiles_update_own on public.profiles;
create policy profiles_update_own on public.profiles for update to authenticated
  using (id = auth.uid()) with check (id = auth.uid());
-- the role itself can NOT be changed from the app
revoke update on public.profiles from authenticated;
grant  update (name, timezone, email_notify, notify_email, theme) on public.profiles to authenticated;

-- Extra holidays (state specific, or lunar festivals after 2027). Everyone can read, nobody can write from the app.
create table if not exists public.holidays (
  id    uuid primary key default gen_random_uuid(),
  date  date not null,
  name  text not null,
  kind  text not null default 'Festival',
  state text,
  unique (date, name)
);
alter table public.holidays enable row level security;
drop policy if exists holidays_read on public.holidays;
create policy holidays_read on public.holidays for select to authenticated using (true);
"""

# tables every mode has (the schema name and role are filled in)
SHARED_TABLES = """
-- ------------------------------------------------------------------ calendar
create table if not exists {s}.events (
  id             uuid primary key default gen_random_uuid(),
  user_id        uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title          text not null check (char_length(title) between 1 and 120),
  type           text not null default 'Other',
  date           date not null,
  start_time     time not null,
  end_time       time not null,
  note           text,
  remind_minutes integer check (remind_minutes in (10, 30, 60, 1440)),
  done           boolean not null default false,
  created_at     timestamptz not null default now(),
  check (end_time > start_time)
);
create index if not exists events_user_date_idx on {s}.events (user_id, date);

create table if not exists {s}.tasks (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title      text not null,
  due        date,
  priority   text not null default 'Medium' check (priority in ('High','Medium','Low')),
  done       boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists tasks_user_idx on {s}.tasks (user_id, done, due);

create table if not exists {s}.diary_entries (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title      text not null default '',
  text       text not null,
  mood       text,
  tags       text[] not null default '{{}}',
  date       date not null default current_date,
  pinned     boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists {s}.focus_sessions (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  started_at timestamptz not null default now(),
  minutes    integer not null check (minutes > 0),
  label      text
);

-- Reminders are delivered by the backend scheduler (backend/app/scheduler.py).
create table if not exists {s}.reminders (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  event_id   uuid not null references {s}.events(id) on delete cascade,
  remind_at  timestamptz not null,
  status     text not null default 'pending' check (status in ('pending','processing','sent','failed')),
  sent_at    timestamptz,
  error      text,
  unique (event_id, remind_at)
);
create index if not exists reminders_due_idx on {s}.reminders (status, remind_at);

create table if not exists {s}.notifications (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title      text not null,
  body       text,
  kind       text not null default 'info',
  link       text,
  read       boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists notifications_user_idx on {s}.notifications (user_id, read, created_at desc);
"""

# files table: the student one links to subjects, the others do not
FILES_TABLE = """
-- Metadata of uploaded files. The files themselves live in the private bucket "{s}-files".
create table if not exists {s}.notes (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  subject_id   uuid{subject_fk},
  category     text not null check (category in ({cats})),
  sub_category text,                    -- certificate type (Hackathon, Internship ...) or bill name
  title        text not null,
  file_path    text not null,           -- <user id>/<random>-<file name>
  file_name    text not null,
  mime         text,
  size         bigint,
  created_at   timestamptz not null default now()
);
create index if not exists notes_user_cat_idx on {s}.notes (user_id, category);
"""

SPECIFIC = {
    "student": """
-- ------------------------------------------------------------------ student only
create table if not exists student.subjects (
  id             uuid primary key default gen_random_uuid(),
  user_id        uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name           text not null,
  target_percent integer not null default 75 check (target_percent between 1 and 100),
  created_at     timestamptz not null default now()
);

create table if not exists student.attendance_records (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  subject_id uuid not null references student.subjects(id) on delete cascade,
  date       date not null default current_date,
  present    boolean not null,
  created_at timestamptz not null default now()
);
create index if not exists attendance_subject_idx on student.attendance_records (subject_id, date);

-- Attendance percentage is always calculated from the saved records.
create or replace view student.subject_attendance_summary with (security_invoker = true) as
  select s.id, s.user_id, s.name, s.target_percent,
         count(a.id) filter (where a.present) as present,
         count(a.id)                          as total
  from student.subjects s
  left join student.attendance_records a on a.subject_id = s.id
  group by s.id;
""",
    "teacher": """
-- ------------------------------------------------------------------ teacher only
create table if not exists teacher.classes (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,  -- the teacher
  name       text not null,            -- e.g. 11A
  subject    text not null,            -- e.g. Physics
  room       text,
  created_at timestamptz not null default now()
);

create table if not exists teacher.absent_records (
  id             uuid primary key default gen_random_uuid(),
  user_id        uuid not null default auth.uid() references auth.users(id) on delete cascade,
  class_id       uuid not null references teacher.classes(id) on delete cascade,
  date           date not null,
  lecture        text not null default '',
  total_students integer check (total_students between 1 and 500),
  rolls          integer[] not null default '{}',     -- absent roll numbers; empty = everyone present
  note           text,
  created_at     timestamptz not null default now(),
  unique (user_id, class_id, date, lecture)           -- saving the same lecture again updates it
);
create index if not exists absent_class_date_idx on teacher.absent_records (class_id, date);
""",
    "general": """
-- ------------------------------------------------------------------ general only
create table if not exists general.bills (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name       text not null,
  amount     numeric(12,2),
  due_date   date,
  paid       boolean not null default false,
  created_at timestamptz not null default now()
);
""",
}

SPECIFIC_TABLES = {"student": ["subjects", "attendance_records"], "teacher": ["classes", "absent_records"], "general": ["bills"]}
ALL_TABLES = ["events", "tasks", "diary_entries", "notes", "notifications", "reminders", "focus_sessions"]


def mode_sql(mode: str) -> str:
    cfg = MODES[mode]
    s = mode
    head = f"""-- =====================================================================================
-- {cfg['title']} database (schema "{s}") - its own tables, security rules and storage bucket "{s}-files".
-- Needs 00_common.sql to be run first.
-- =====================================================================================
create schema if not exists {s};
grant usage on schema {s} to authenticated, service_role;
-- tables created below are usable by the API roles (Row Level Security still decides which rows)
alter default privileges in schema {s} grant all on tables to authenticated, service_role;
alter default privileges in schema {s} grant all on sequences to authenticated, service_role;
"""
    subject_fk = " references student.subjects(id) on delete cascade" if mode == "student" else ""
    body = SHARED_TABLES.format(s=s) + SPECIFIC[mode] + FILES_TABLE.format(s=s, subject_fk=subject_fk, cats=cfg["categories"])
    tables = ALL_TABLES + SPECIFIC_TABLES[mode]
    rls = f"""
-- ------------------------------------------------------------------ security (Row Level Security)
-- Own rows only, AND only if the user's saved role is "{s}". A user of another mode gets nothing.
do $$
declare t text;
begin
  foreach t in array array[{', '.join("'" + x + "'" for x in tables)}] loop
    execute format('alter table {s}.%I enable row level security', t);
    execute format('drop policy if exists %I on {s}.%I', t || '_own', t);
    execute format(
      'create policy %I on {s}.%I for all to authenticated using (user_id = auth.uid() and public.app_role() = %L) with check (user_id = auth.uid() and public.app_role() = %L)',
      t || '_own', t, '{s}', '{s}');
  end loop;
end $$;

-- ------------------------------------------------------------------ file storage for this mode
-- Private bucket, up to {MAX_FILE_BYTES // 1048576} MB per file. A user can only touch the folder named after their user id.
insert into storage.buckets (id, name, public, file_size_limit)
values ('{s}-files', '{s}-files', false, {MAX_FILE_BYTES})
on conflict (id) do update set file_size_limit = excluded.file_size_limit;

drop policy if exists "{s}_files_select_own" on storage.objects;
create policy "{s}_files_select_own" on storage.objects for select to authenticated
  using (bucket_id = '{s}-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = '{s}');
drop policy if exists "{s}_files_insert_own" on storage.objects;
create policy "{s}_files_insert_own" on storage.objects for insert to authenticated
  with check (bucket_id = '{s}-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = '{s}');
drop policy if exists "{s}_files_update_own" on storage.objects;
create policy "{s}_files_update_own" on storage.objects for update to authenticated
  using (bucket_id = '{s}-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = '{s}');
drop policy if exists "{s}_files_delete_own" on storage.objects;
create policy "{s}_files_delete_own" on storage.objects for delete to authenticated
  using (bucket_id = '{s}-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = '{s}');
"""
    return head + body + rls


EXPOSE = """-- =====================================================================================
-- 04_expose.sql - run LAST. Lets the Supabase API (PostgREST) see the three mode schemas.
-- (Same as Dashboard -> Project Settings -> API -> "Exposed schemas": add student, teacher, general.)
-- =====================================================================================
alter role authenticator set pgrst.db_schemas = 'public, storage, graphql_public, student, teacher, general';
notify pgrst, 'reload config';
notify pgrst, 'reload schema';
"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = {"00_common.sql": COMMON}
    for i, mode in enumerate(MODES, 1):
        files[f"0{i}_{mode}.sql"] = mode_sql(mode)
    files["04_expose.sql"] = EXPOSE
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8")
    (OUT / "schema_all.sql").write_text("\n\n".join(files.values()), encoding="utf-8")
    print("written:", ", ".join(list(files) + ["schema_all.sql"]))


if __name__ == "__main__":
    main()
