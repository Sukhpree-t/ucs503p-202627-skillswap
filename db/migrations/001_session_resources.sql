-- Migration: 001_session_resources.sql
-- US-24: Share collaboration links in a session

create table if not exists public.session_resources (
  id          uuid primary key default gen_random_uuid(),
  booking_id  uuid not null references public.bookings(id) on delete cascade,
  added_by    uuid not null references public.profiles(id),
  tool        text not null,
  title       text not null,
  url         text not null,
  created_at  timestamptz not null default now()
);

create index if not exists session_resources_booking_idx on public.session_resources (booking_id, created_at);

alter table public.session_resources enable row level security;

-- RLS: no direct client writes (backend/service_role only); participants of the booking may SELECT
drop policy if exists resources_read on public.session_resources;
create policy resources_read on public.session_resources for select to authenticated using (
  exists (select 1 from public.bookings b where b.id = booking_id and auth.uid() in (b.learner_id, b.mentor_id))
  or is_admin()
);
