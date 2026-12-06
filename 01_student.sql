-- =====================================================================================
-- Student database (schema "student") - its own tables, security rules and storage bucket "student-files".
-- Needs 00_common.sql to be run first.
-- =====================================================================================
create schema if not exists student;
grant usage on schema student to authenticated, service_role;
-- tables created below are usable by the API roles (Row Level Security still decides which rows)
alter default privileges in schema student grant all on tables to authenticated, service_role;
alter default privileges in schema student grant all on sequences to authenticated, service_role;

-- ------------------------------------------------------------------ calendar
create table if not exists student.events (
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
create index if not exists events_user_date_idx on student.events (user_id, date);

create table if not exists student.tasks (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title      text not null,
  due        date,
  priority   text not null default 'Medium' check (priority in ('High','Medium','Low')),
  done       boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists tasks_user_idx on student.tasks (user_id, done, due);

create table if not exists student.diary_entries (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title      text not null default '',
  text       text not null,
  mood       text,
  tags       text[] not null default '{}',
  date       date not null default current_date,
  pinned     boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists student.focus_sessions (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  started_at timestamptz not null default now(),
  minutes    integer not null check (minutes > 0),
  label      text
);

-- Reminders are delivered by the backend scheduler (backend/app/scheduler.py).
create table if not exists student.reminders (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  event_id   uuid not null references student.events(id) on delete cascade,
  remind_at  timestamptz not null,
  status     text not null default 'pending' check (status in ('pending','processing','sent','failed')),
  sent_at    timestamptz,
  error      text,
  unique (event_id, remind_at)
);
create index if not exists reminders_due_idx on student.reminders (status, remind_at);

create table if not exists student.notifications (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title      text not null,
  body       text,
  kind       text not null default 'info',
  link       text,
  read       boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists notifications_user_idx on student.notifications (user_id, read, created_at desc);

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

-- Metadata of uploaded files. The files themselves live in the private bucket "student-files".
create table if not exists student.notes (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  subject_id   uuid references student.subjects(id) on delete cascade,
  category     text not null check (category in ('Notes','Certificate')),
  sub_category text,                    -- certificate type (Hackathon, Internship ...) or bill name
  title        text not null,
  file_path    text not null,           -- <user id>/<random>-<file name>
  file_name    text not null,
  mime         text,
  size         bigint,
  created_at   timestamptz not null default now()
);
create index if not exists notes_user_cat_idx on student.notes (user_id, category);

-- ------------------------------------------------------------------ security (Row Level Security)
-- Own rows only, AND only if the user's saved role is "student". A user of another mode gets nothing.
do $$
declare t text;
begin
  foreach t in array array['events', 'tasks', 'diary_entries', 'notes', 'notifications', 'reminders', 'focus_sessions', 'subjects', 'attendance_records'] loop
    execute format('alter table student.%I enable row level security', t);
    execute format('drop policy if exists %I on student.%I', t || '_own', t);
    execute format(
      'create policy %I on student.%I for all to authenticated using (user_id = auth.uid() and public.app_role() = %L) with check (user_id = auth.uid() and public.app_role() = %L)',
      t || '_own', t, 'student', 'student');
  end loop;
end $$;

-- ------------------------------------------------------------------ file storage for this mode
-- Private bucket, up to 50 MB per file. A user can only touch the folder named after their user id.
insert into storage.buckets (id, name, public, file_size_limit)
values ('student-files', 'student-files', false, 52428800)
on conflict (id) do update set file_size_limit = excluded.file_size_limit;

drop policy if exists "student_files_select_own" on storage.objects;
create policy "student_files_select_own" on storage.objects for select to authenticated
  using (bucket_id = 'student-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'student');
drop policy if exists "student_files_insert_own" on storage.objects;
create policy "student_files_insert_own" on storage.objects for insert to authenticated
  with check (bucket_id = 'student-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'student');
drop policy if exists "student_files_update_own" on storage.objects;
create policy "student_files_update_own" on storage.objects for update to authenticated
  using (bucket_id = 'student-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'student');
drop policy if exists "student_files_delete_own" on storage.objects;
create policy "student_files_delete_own" on storage.objects for delete to authenticated
  using (bucket_id = 'student-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'student');
