const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {PGlite}=require('@electric-sql/pglite');
(async()=>{
 const db=new PGlite();
 try {
  await db.exec(`create table calls(id uuid primary key default gen_random_uuid());
   create table transcript_chunks(id uuid default gen_random_uuid() primary key, call_id uuid references calls(id) on delete cascade, lead_id uuid, speaker text not null, text text not null, chunk_type text not null default 'final', sequence_order integer not null, confidence float, created_at timestamptz default now());`);
  const call=(await db.query('insert into calls default values returning id')).rows[0].id;
  const other=(await db.query('insert into calls default values returning id')).rows[0].id;
  const add=(c,seq,text,at)=>db.query("insert into transcript_chunks(call_id,speaker,text,sequence_order,created_at) values ($1,'seller',$2,$3,$4)",[c,text,seq,at]);
  await add(call,0,'old zero','2026-12-01');await add(call,1,'old one','2026-12-01');
  await add(call,0,'new zero','2026-12-02');await add(call,1,'new one','2026-12-02');await add(call,2,'two','2026-12-02');
  await add(other,0,'other zero','2026-12-01');
  const migration=fs.readFileSync(path.join(__dirname,'../supabase/migrations/20261213_transcript_chunk_dedupe.sql'),'utf8');
  await db.exec(migration);await db.exec(migration);
  const rows=(await db.query('select call_id,sequence_order,text from transcript_chunks order by call_id=$1 desc,sequence_order',[call])).rows;
  assert.deepEqual(rows.filter(r=>r.call_id===call).map(r=>r.text),['new zero','new one','two']);
  assert.equal(rows.filter(r=>r.call_id===other).length,1);
  await assert.rejects(add(call,1,'again','2026-12-03'),/duplicate key/);
  await db.query("insert into transcript_chunks(call_id,speaker,text,sequence_order) values ($1,'sophia','retried',1) on conflict (call_id,sequence_order) do update set text=excluded.text",[call]);
  assert.equal((await db.query('select text from transcript_chunks where call_id=$1 and sequence_order=1',[call])).rows[0].text,'retried');
  assert.equal((await db.query('select count(*)::int n from transcript_chunks where call_id=$1',[call])).rows[0].n,3);
  console.log('transcript chunk dedupe checks passed');
 } finally { await db.close(); }
})().catch(error=>{console.error(error);process.exit(1);});
