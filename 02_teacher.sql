-- =====================================================================================
-- Teacher database (schema "teacher") - its own tables, security rules and storage bucket "teacher-files".
-- Needs 00_common.sql to be run first.
-- =====================================================================================
create schema if not exists teacher;
grant usage on schema teacher to authenticated, service_role;
-- tables created below are usable by the API roles (Row Level Security still decides which rows)
alter default privileges in schema teacher grant all on tables to authenticated, service_role;
alter default privileges in schema teacher grant all on sequences to authenticated, service_role;

-- ------------------------------------------------------------------ calendar
create table if not exists teacher.events (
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
create index if not exists events_user_date_idx on teacher.events (user_id, date);

create table if not exists teacher.tasks (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title      text not null,
  due        date,
  priority   text not null default 'Medium' check (priority in ('High','Medium','Low')),
  done       boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists tasks_user_idx on teacher.tasks (user_id, done, due);

create table if not exists teacher.diary_entries (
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

create table if not exists teacher.focus_sessions (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  started_at timestamptz not null default now(),
  minutes    integer not null check (minutes > 0),
  label      text
);

-- Reminders are delivered by the backend scheduler (backend/app/scheduler.py).
create table if not exists teacher.reminders (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  event_id   uuid not null references teacher.events(id) on delete cascade,
  remind_at  timestamptz not null,
  status     text not null default 'pending' check (status in ('pending','processing','sent','failed')),
  sent_at    timestamptz,
  error      text,
  unique (event_id, remind_at)
);
create index if not exists reminders_due_idx on teacher.reminders (status, remind_at);

create table if not exists teacher.notifications (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title      text not null,
  body       text,
  kind       text not null default 'info',
  link       text,
  read       boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists notifications_user_idx on teacher.notifications (user_id, read, created_at desc);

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

-- Metadata of uploaded files. The files themselves live in the private bucket "teacher-files".
create table if not exists teacher.notes (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  subject_id   uuid,
  category     text not null check (category in ('Notes')),
  sub_category text,                    -- certificate type (Hackathon, Internship ...) or bill name
  title        text not null,
  file_path    text not null,           -- <user id>/<random>-<file name>
  file_name    text not null,
  mime         text,
  size         bigint,
  created_at   timestamptz not null default now()
);
create index if not exists notes_user_cat_idx on teacher.notes (user_id, category);

-- ------------------------------------------------------------------ security (Row Level Security)
-- Own rows only, AND only if the user's saved role is "teacher". A user of another mode gets nothing.
do $$
declare t text;
begin
  foreach t in array array['events', 'tasks', 'diary_entries', 'notes', 'notifications', 'reminders', 'focus_sessions', 'classes', 'absent_records'] loop
    execute format('alter table teacher.%I enable row level security', t);
    execute format('drop policy if exists %I on teacher.%I', t || '_own', t);
    execute format(
      'create policy %I on teacher.%I for all to authenticated using (user_id = auth.uid() and public.app_role() = %L) with check (user_id = auth.uid() and public.app_role() = %L)',
      t || '_own', t, 'teacher', 'teacher');
  end loop;
end $$;

-- ------------------------------------------------------------------ file storage for this mode
-- Private bucket, up to 50 MB per file. A user can only touch the folder named after their user id.
insert into storage.buckets (id, name, public, file_size_limit)
values ('teacher-files', 'teacher-files', false, 52428800)
on conflict (id) do update set file_size_limit = excluded.file_size_limit;

drop policy if exists "teacher_files_select_own" on storage.objects;
create policy "teacher_files_select_own" on storage.objects for select to authenticated
  using (bucket_id = 'teacher-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'teacher');
drop policy if exists "teacher_files_insert_own" on storage.objects;
create policy "teacher_files_insert_own" on storage.objects for insert to authenticated
  with check (bucket_id = 'teacher-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'teacher');
drop policy if exists "teacher_files_update_own" on storage.objects;
create policy "teacher_files_update_own" on storage.objects for update to authenticated
  using (bucket_id = 'teacher-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'teacher');
drop policy if exists "teacher_files_delete_own" on storage.objects;
create policy "teacher_files_delete_own" on storage.objects for delete to authenticated
  using (bucket_id = 'teacher-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'teacher');
