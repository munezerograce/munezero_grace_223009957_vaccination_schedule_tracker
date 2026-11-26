-- Run using the Supabase SQL Editor after Django migrations.
-- Browser traffic uses Django. Direct Supabase reads are limited to the signed-in guardian.
alter table public.children enable row level security;
alter table public.doses enable row level security;

revoke all on public.children, public.doses, public.children_workers,
    public.tracker_worker, public.tracker_vaccine, public.tracker_schedule,
    public.tracker_correction, public.tracker_appointment, public.tracker_demoaccount
from anon, authenticated;

grant select on public.children, public.doses to authenticated;

drop policy if exists tracker_guardian_children on public.children;
create policy tracker_guardian_children on public.children for select to authenticated
using ((select auth.uid()) = guardian_id);

drop policy if exists tracker_guardian_doses on public.doses;
create policy tracker_guardian_doses on public.doses for select to authenticated
using (exists (select 1 from public.children where id = doses.child_id
    and guardian_id = (select auth.uid())));

alter table public.children_workers enable row level security;
alter table public.tracker_worker enable row level security;
alter table public.tracker_vaccine enable row level security;
alter table public.tracker_schedule enable row level security;
alter table public.tracker_correction enable row level security;
alter table public.tracker_appointment enable row level security;
alter table public.tracker_demoaccount enable row level security;
