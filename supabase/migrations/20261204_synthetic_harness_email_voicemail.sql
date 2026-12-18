alter table public.synthetic_harness_runs drop constraint if exists synthetic_harness_runs_kind_check;
alter table public.synthetic_harness_runs add constraint synthetic_harness_runs_kind_check check (kind in ('discover', 'call', 'sms', 'email', 'voicemail'));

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
      and (r.kind not in ('call', 'voicemail') or (select count(*) from public.synthetic_harness_runs a where a.kind in ('call', 'voicemail') and a.status = 'claimed') < greatest(1, least(p_max_active_calls, 2)))
      and (r.kind <> 'voicemail' or not exists (select 1 from public.synthetic_harness_runs v where v.kind = 'voicemail' and v.id <> r.id and v.result ? 'call_sid'))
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

revoke all on function public.claim_synthetic_harness_run(text, integer) from public, anon, authenticated;
grant execute on function public.claim_synthetic_harness_run(text, integer) to service_role;
