-- GYMORA: lock down the application tables in Supabase.
--
-- Run this once in the Supabase SQL Editor AFTER the schema exists
-- (after `python scripts/migrate_to_supabase.py` or the first app start).
--
-- Why: SQLAlchemy creates its tables in `public` as the `postgres` role, and
-- Supabase's default grants can expose them through the public API (the anon
-- key / PostgREST). The Flask app connects as the table owner, which bypasses
-- row level security, so enabling RLS with no policies blocks the public API
-- without affecting the app.
--
-- Re-run it after creating new tables. Safe to run more than once.

alter table public.users               enable row level security;
alter table public.trainers            enable row level security;
alter table public.members             enable row level security;
alter table public.plans               enable row level security;
alter table public.payments            enable row level security;
alter table public.memberships         enable row level security;
alter table public.attendance          enable row level security;
alter table public.equipment           enable row level security;
alter table public.maintenance_reports enable row level security;
alter table public.workout_plans       enable row level security;
alter table public.exercises           enable row level security;
alter table public.notifications       enable row level security;

revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;

-- Stop future tables created by the app role from being granted to the API roles.
alter default privileges for role postgres in schema public revoke all on tables from anon, authenticated;
alter default privileges for role postgres in schema public revoke all on sequences from anon, authenticated;

-- Verify (optional): every row should show rowsecurity = true.
-- select tablename, rowsecurity from pg_tables where schemaname = 'public' order by tablename;
