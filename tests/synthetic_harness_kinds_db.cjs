const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {PGlite}=require('@electric-sql/pglite');
(async()=>{
 const db=new PGlite();
 try {
  await db.exec(`create role anon;create role authenticated;create role service_role;
   create table tenants(id uuid primary key);insert into tenants values ('00000000-0000-0000-0000-000000000001');`);
  const read=name=>fs.readFileSync(path.join(__dirname,'../supabase/migrations',name),'utf8');
  await db.exec(read('20261203_synthetic_harness.sql'));
  await assert.rejects(db.query("insert into synthetic_harness_runs(kind) values ('email')"),/check/);
  const later=read('20261204_synthetic_harness_email_voicemail.sql');
  await db.exec(later);await db.exec(later);
  await assert.rejects(db.query("insert into synthetic_harness_runs(kind) values ('fax')"),/check/);
  const add=kind=>db.query("insert into synthetic_harness_runs(kind) values ($1) returning id",[kind]).then(r=>r.rows[0].id);
  const claim=()=>db.query("select * from claim_synthetic_harness_run('w',5)").then(r=>r.rows[0]);
  const upd=(id,s,p)=>db.query("select (update_synthetic_harness_run($1,$2,$3)).*",[id,s,p]).then(r=>r.rows[0]);
  const e1=await add('email'),v1=await add('voicemail'),c1=await add('call'),c2=await add('call');
  assert.equal((await claim()).id,e1);
  assert.equal((await claim()).id,v1);
  assert.equal((await claim()).id,c1);
  assert.equal(await claim(),undefined);
  await upd(v1,null,{call_sid:'CAone'});await upd(v1,'done',{});
  assert.equal((await claim()).id,c2);
  await upd(c1,'done',{});await upd(c2,'done',{});
  const v2=await add('voicemail');
  assert.equal(await claim(),undefined);
  assert.equal((await db.query('select status from synthetic_harness_runs where id=$1',[v2])).rows[0].status,'pending');
  for (const role of ['anon','authenticated']) {
   assert.equal((await db.query(`select has_function_privilege('${role}','claim_synthetic_harness_run(text,integer)','execute') p`)).rows[0].p,false);
  }
  console.log('synthetic harness kind checks passed');
 } finally { await db.close(); }
})().catch(error=>{console.error(error);process.exit(1);});
