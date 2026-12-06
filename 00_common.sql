-- =====================================================================================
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
