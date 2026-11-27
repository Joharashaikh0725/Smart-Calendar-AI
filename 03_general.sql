-- =====================================================================================
-- General database (schema "general") - its own tables, security rules and storage bucket "general-files".
-- Needs 00_common.sql to be run first.
-- =====================================================================================
create schema if not exists general;
grant usage on schema general to authenticated, service_role;
-- tables created below are usable by the API roles (Row Level Security still decides which rows)
alter default privileges in schema general grant all on tables to authenticated, service_role;
alter default privileges in schema general grant all on sequences to authenticated, service_role;

-- ------------------------------------------------------------------ calendar
create table if not exists general.events (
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
create index if not exists events_user_date_idx on general.events (user_id, date);

create table if not exists general.tasks (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title      text not null,
  due        date,
  priority   text not null default 'Medium' check (priority in ('High','Medium','Low')),
  done       boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists tasks_user_idx on general.tasks (user_id, done, due);

create table if not exists general.diary_entries (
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

create table if not exists general.focus_sessions (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  started_at timestamptz not null default now(),
  minutes    integer not null check (minutes > 0),
  label      text
);

-- Reminders are delivered by the backend scheduler (backend/app/scheduler.py).
create table if not exists general.reminders (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  event_id   uuid not null references general.events(id) on delete cascade,
  remind_at  timestamptz not null,
  status     text not null default 'pending' check (status in ('pending','processing','sent','failed')),
  sent_at    timestamptz,
  error      text,
  unique (event_id, remind_at)
);
create index if not exists reminders_due_idx on general.reminders (status, remind_at);

create table if not exists general.notifications (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null default auth.uid() references auth.users(id) on delete cascade,
  title      text not null,
  body       text,
  kind       text not null default 'info',
  link       text,
  read       boolean not null default false,
  created_at timestamptz not null default now()
);
create index if not exists notifications_user_idx on general.notifications (user_id, read, created_at desc);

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

-- Metadata of uploaded files. The files themselves live in the private bucket "general-files".
create table if not exists general.notes (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users(id) on delete cascade,
  subject_id   uuid,
  category     text not null check (category in ('Bill')),
  sub_category text,                    -- certificate type (Hackathon, Internship ...) or bill name
  title        text not null,
  file_path    text not null,           -- <user id>/<random>-<file name>
  file_name    text not null,
  mime         text,
  size         bigint,
  created_at   timestamptz not null default now()
);
create index if not exists notes_user_cat_idx on general.notes (user_id, category);

-- ------------------------------------------------------------------ security (Row Level Security)
-- Own rows only, AND only if the user's saved role is "general". A user of another mode gets nothing.
do $$
declare t text;
begin
  foreach t in array array['events', 'tasks', 'diary_entries', 'notes', 'notifications', 'reminders', 'focus_sessions', 'bills'] loop
    execute format('alter table general.%I enable row level security', t);
    execute format('drop policy if exists %I on general.%I', t || '_own', t);
    execute format(
      'create policy %I on general.%I for all to authenticated using (user_id = auth.uid() and public.app_role() = %L) with check (user_id = auth.uid() and public.app_role() = %L)',
      t || '_own', t, 'general', 'general');
  end loop;
end $$;

-- ------------------------------------------------------------------ file storage for this mode
-- Private bucket, up to 50 MB per file. A user can only touch the folder named after their user id.
insert into storage.buckets (id, name, public, file_size_limit)
values ('general-files', 'general-files', false, 52428800)
on conflict (id) do update set file_size_limit = excluded.file_size_limit;

drop policy if exists "general_files_select_own" on storage.objects;
create policy "general_files_select_own" on storage.objects for select to authenticated
  using (bucket_id = 'general-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'general');
drop policy if exists "general_files_insert_own" on storage.objects;
create policy "general_files_insert_own" on storage.objects for insert to authenticated
  with check (bucket_id = 'general-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'general');
drop policy if exists "general_files_update_own" on storage.objects;
create policy "general_files_update_own" on storage.objects for update to authenticated
  using (bucket_id = 'general-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'general');
drop policy if exists "general_files_delete_own" on storage.objects;
create policy "general_files_delete_own" on storage.objects for delete to authenticated
  using (bucket_id = 'general-files' and (storage.foldername(name))[1] = auth.uid()::text and public.app_role() = 'general');
