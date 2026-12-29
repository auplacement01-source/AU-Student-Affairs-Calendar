-- Run this once in Supabase Dashboard → SQL Editor.
-- The Streamlit server uses the service_role key stored in its private secrets;
-- never put that key in frontend code, source control, or a public message.
create table if not exists public.portal_state (
    id integer primary key check (id = 1),
    activities jsonb not null default '[]'::jsonb,
    settings jsonb not null default '{}'::jsonb,
    updated_at timestamptz not null default now()
);

alter table public.portal_state enable row level security;

-- Server-side service_role is used by Streamlit and bypasses RLS.
-- No anon/authenticated policies are added, so browser clients cannot read/write this table directly.
grant all on table public.portal_state to service_role;
