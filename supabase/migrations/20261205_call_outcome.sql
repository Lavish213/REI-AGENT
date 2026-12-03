alter table public.calls add column if not exists call_outcome text;
alter table public.calls drop constraint if exists calls_call_outcome_check;
alter table public.calls add constraint calls_call_outcome_check check (call_outcome is null or call_outcome in ('voicemail', 'unreachable', 'stop_requested', 'appointment_set', 'callback_set', 'wrong_person', 'not_interested', 'conversation', 'no_conversation'));
create index if not exists idx_calls_call_outcome on public.calls (tenant_id, call_outcome, created_at desc) where call_outcome is not null;
