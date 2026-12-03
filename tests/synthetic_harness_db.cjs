const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {PGlite}=require('@electric-sql/pglite');
(async()=>{
 const db=new PGlite();
 try {
  await db.exec(`create role anon;create role authenticated;create role service_role;
   create table tenants(id uuid primary key);insert into tenants values ('00000000-0000-0000-0000-000000000001');`);
  const migration=fs.readFileSync(path.join(__dirname,'../supabase/migrations/20261203_synthetic_harness.sql'),'utf8');
  await db.exec(migration);await db.exec(migration);
  const add=kind=>db.query("insert into synthetic_harness_runs(kind) values ($1) returning id",[kind]).then(r=>r.rows[0].id);
  const claim=()=>db.query("select * from claim_synthetic_harness_run('w',5)").then(r=>r.rows[0]);
  const upd=(id,s,p)=>db.query("select (update_synthetic_harness_run($1,$2,$3)).*",[id,s,p]).then(r=>r.rows[0]);
  const c1=await add('call'),c2=await add('call'),c3=await add('call'),s1=await add('sms');
  assert.equal((await claim()).id,c1);assert.equal((await claim()).id,c2);
  assert.equal((await claim()).id,s1);
  assert.equal(await claim(),undefined);
  await upd(c1,'done',{a:1});
  assert.equal((await claim()).id,c3);
  let row=await upd(c1,'failed',{b:2});
  assert.equal(row.status,'done');assert.deepEqual(row.result,{a:1,b:2});
  await assert.rejects(upd(c2,'pending',{}),/Invalid harness status/);
  await assert.rejects(upd('00000000-0000-0000-0000-0000000000ff',null,{}),/not found/);
  await db.query("update synthetic_harness_runs set claimed_at=now()-interval '11 minutes' where id=$1",[c2]);
  const stale=await add('discover');
  assert.equal((await claim()).id,stale);
  row=(await db.query('select status,result from synthetic_harness_runs where id=$1',[c2])).rows[0];
  assert.equal(row.status,'failed');assert.equal(row.result.error,'claim_expired');
  const old=await add('discover');await db.query("update synthetic_harness_runs set created_at=now()-interval '31 minutes' where id=$1",[old]);
  assert.equal(await claim(),undefined);
  for (const role of ['anon','authenticated']) {
   assert.equal((await db.query(`select has_table_privilege('${role}','synthetic_harness_runs','select') p`)).rows[0].p,false);
   assert.equal((await db.query(`select has_function_privilege('${role}','claim_synthetic_harness_run(text,integer)','execute') p`)).rows[0].p,false);
  }
  console.log('synthetic harness database checks passed');
 } finally { await db.close(); }
})().catch(error=>{console.error(error);process.exit(1);});
