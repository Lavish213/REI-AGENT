delete from public.transcript_chunks t
using public.transcript_chunks newer
where t.call_id = newer.call_id
  and t.sequence_order = newer.sequence_order
  and (t.created_at, t.id::text) < (newer.created_at, newer.id::text);
create unique index if not exists transcript_chunks_call_sequence_key on public.transcript_chunks (call_id, sequence_order);
