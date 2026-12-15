create table if not exists public.synthetic_harness_runs (
    id uuid primary key default gen_random_uuid(),
    tenant_id uuid not null default '00000000-0000-0000-0000-000000000001' references public.tenants(id),
    kind text not null check (kind in ('discover', 'call', 'sms')),
    status text not null default 'pending' check (status in ('pending', 'claimed', 'done', 'failed')),
    request jsonb not null default '{}'::jsonb,
    result jsonb not null default '{}'::jsonb,
    claimed_by text,
    created_at timestamptz not null default clock_timestamp(),
    claimed_at timestamptz,
    finished_at timestamptz,
    updated_at timestamptz not null default clock_timestamp()
);
create index if not exists idx_synthetic_harness_runs_pending on public.synthetic_harness_runs (created_at) where status = 'pending';
alter table public.synthetic_harness_runs enable row level security;
revoke all on public.synthetic_harness_runs from public, anon, authenticated;
grant select, insert, update on public.synthetic_harness_runs to service_role;

create or replace function public.claim_synthetic_harness_run(p_worker text, p_max_active_calls integer default 2)
returns setof public.synthetic_harness_runs language plpgsql security definer set search_path = public
as $$
declare
    picked uuid;
begin
    perform pg_advisory_xact_lock(hashtext('synthetic_harness_claim'));
    update public.synthetic_harness_runs set status = 'failed', result = result || jsonb_build_object('error', 'claim_expired'), finished_at = clock_timestamp(), updated_at = clock_timestamp()
    where status = 'claimed' and claimed_at < clock_timestamp() - interval '10 minutes';
    select id into picked from public.synthetic_harness_runs r
    where r.status = 'pending'
      and r.created_at > clock_timestamp() - interval '30 minutes'
      and (r.kind <> 'call' or (select count(*) from public.synthetic_harness_runs a where a.kind = 'call' and a.status = 'claimed') < greatest(1, least(p_max_active_calls, 2)))
    order by r.created_at
    limit 1
    for update skip locked;
    if picked is null then
        return;
    end if;
    return query update public.synthetic_harness_runs set status = 'claimed', claimed_by = p_worker, claimed_at = clock_timestamp(), updated_at = clock_timestamp()
    where id = picked returning *;
end;
$$;

create or replace function public.update_synthetic_harness_run(p_id uuid, p_status text, p_patch jsonb)
returns public.synthetic_harness_runs language plpgsql security definer set search_path = public
as $$
declare
    row public.synthetic_harness_runs%rowtype;
begin
    if p_status is not null and p_status not in ('claimed', 'done', 'failed') then
        raise exception 'Invalid harness status';
    end if;
    update public.synthetic_harness_runs set
        result = result || coalesce(p_patch, '{}'::jsonb),
        status = case when status in ('done', 'failed') then status else coalesce(p_status, status) end,
        finished_at = case when finished_at is null and p_status in ('done', 'failed') then clock_timestamp() else finished_at end,
        updated_at = clock_timestamp()
    where id = p_id
    returning * into row;
    if not found then
        raise exception 'Harness run not found';
    end if;
    return row;
end;
$$;

create or replace function public.get_synthetic_harness_run(p_id uuid)
returns public.synthetic_harness_runs language sql security definer set search_path = public
as $$
    select * from public.synthetic_harness_runs where id = p_id;
$$;

revoke all on function public.claim_synthetic_harness_run(text, integer) from public, anon, authenticated;
revoke all on function public.update_synthetic_harness_run(uuid, text, jsonb) from public, anon, authenticated;
revoke all on function public.get_synthetic_harness_run(uuid) from public, anon, authenticated;
grant execute on function public.claim_synthetic_harness_run(text, integer) to service_role;
grant execute on function public.update_synthetic_harness_run(uuid, text, jsonb) to service_role;
grant execute on function public.get_synthetic_harness_run(uuid) to service_role;
