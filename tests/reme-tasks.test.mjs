import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {callRemeTask,invalidateReme,normalizeReme} from '../lib/reme-task-client.mjs';
import {setYuexiGrant} from '../lib/yuexi-client.mjs';
import {testRemeAuthorization} from '../lib/reme-acceptance.mjs';
import {sign,verify} from '../lib/control-protocol.mjs';
const owner='a'.repeat(64),secret='synthetic-transport-test-value-000000000';
const jid='b'.repeat(32);
function fixture(){
 const sql=new DatabaseSync(':memory:');
 for(const name of ['0006_yuexi_grants','0007_yuexi_authorization','0008_yuexi_dispatch','0010_reme_tasks'])sql.exec(readFileSync('drizzle/'+name+'.sql','utf8'));
 const db={prepare(q){return {bind(...v){return {async first(){return sql.prepare(q).get(...v)},async run(){return sql.prepare(q).run(...v)}}}}}};
 return {db,sql,now:1001,phases:[],commits:0,scope:'write',step:0,state:'queued',afterPrepare:async()=>{},lost:false};
}
async function setup(){
 const f=fixture();await setYuexiGrant(f.db,owner,{action:'authorize',limited:true,minutes:60},1000);
 f.fetcher=async(url,options)=>{
  const e=JSON.parse(options.body);f.phases.push(e.phase);
  assert.equal(url,'https://control.clemio.top/yuexi');assert.equal(options.redirect,'manual');
  assert.equal(await verify(secret,`mio-yuexi-reme-${e.phase}-v1\n`+options.body,options.headers['x-mio-yuexi-signature']),true);
  let r={protocol:e.protocol,phase:e.phase,owner:e.owner,state:f.state,task_id:jid,scope:f.scope,step:f.step};
  if(e.phase==='submit')f.scope=e.scope;
  if(e.phase==='prepare'){
   r={...r,state:'prepared',preparation_id:'c'.repeat(32),digest:'d'.repeat(64),expires:f.now+25};await f.afterPrepare();
  }
  if(e.phase==='commit'){
   f.commits++;assert.equal(e.permit.owner,owner);assert.equal(e.permit.job,jid);assert.equal(e.permit.scope,f.scope);
   assert.ok(e.permit.expires<=f.now+5);assert.equal(f.sql.prepare('SELECT state FROM reme_runs').get().state,'committing');
   f.step++;if(f.lost)throw Error('synthetic lost response');
   r={...r,state:'running'};
  }
  if(e.phase==='invalidate')r={...r,state:'cancelled'};
  const raw=JSON.stringify(r);
  return new Response(raw,{headers:{'x-mio-yuexi-response':await sign(secret,'mio-yuexi-reply-v1\n'+options.headers['x-mio-yuexi-nonce']+'\n'+raw)}});
 };
 f.call=(name,args,extra={})=>callRemeTask({db:f.db,owner,secret,name,args,enabled:true,fetcher:f.fetcher,clock:()=>f.now,...extra});
 f.submit=()=>f.call('yuexi_task_submit',{request_key:'submit-request-001',task:'更新一条虚构记录。',scope:f.scope});
 f.run=()=>f.call('yuexi_task_run',{request_key:'run-request-001',task_id:jid});
 return f;
}
test('task submission is generic, persistent and deduplicated; altered payload denied',async()=>{
 const f=await setup();assert.equal((await f.submit()).task_id,jid);
 assert.equal((await f.submit()).task_id,jid);assert.deepEqual(f.phases,['submit']);
 const r=await f.call('yuexi_task_submit',{request_key:'submit-request-001',task:'不同内容',scope:'write'});
 assert.equal(r.state,'request_key_conflict');assert.deepEqual(f.phases,['submit']);
});
test('default off, inactive grants and model-supplied identity cannot submit',async()=>{
 const f=await setup();assert.equal((await f.call('yuexi_task_status',{task_id:jid},{enabled:false})).state,'disabled');
 assert.throws(()=>normalizeReme('yuexi_task_submit',{owner,request_key:'abcdefgh',task:'x',scope:'read'}));
 await setYuexiGrant(f.db,owner,{action:'revoke'},1001);
 assert.equal((await f.submit()).state,'authorization_required');assert.equal(f.commits,0);
});
test('prepare/commit binds a one-time short permit; status and duplicate run never execute',async()=>{
 const f=await setup();await f.submit();assert.equal((await f.run()).state,'running');
 await f.call('yuexi_task_status',{task_id:jid});await f.run();
 assert.equal(f.commits,1);assert.deepEqual(f.phases,['submit','prepare','commit','status','status']);
});
test('revocation, expiration and regrant between phases prevent commit',async()=>{
 for(const mode of ['revoke','expired','regrant']){
  const f=await setup();await f.submit();f.afterPrepare=async()=>{
   if(mode==='expired')f.sql.exec('UPDATE yuexi_grants SET expires=1001');
   else await setYuexiGrant(f.db,owner,{action:'revoke'},1001);
   if(mode==='regrant')await setYuexiGrant(f.db,owner,{action:'authorize',limited:false,minutes:480},1001);
  };
  assert.equal((await f.run()).state,'authorization_required');assert.equal(f.commits,0);
 }
});
test('ambiguous execution uses status-only reconciliation with the same key',async()=>{
 const f=await setup();await f.submit();f.lost=true;
 assert.equal((await f.run()).state,'uncertain');await f.run();assert.equal(f.commits,1);
 assert.equal(f.phases.at(-1),'status');
});
test('owner isolation is enforced before any task query or execution',async()=>{
 const f=await setup();await f.submit();
 await setYuexiGrant(f.db,'e'.repeat(64),{action:'authorize',limited:false,minutes:60},1000);
 await assert.rejects(f.call('yuexi_task_status',{task_id:jid},{owner:'e'.repeat(64)}),/not_found/);
 assert.deepEqual(f.phases,['submit']);
});
test('revoke notification cancels old tasks; delivery failure retains a durable outbox',async()=>{
 const f=await setup();await f.submit();await setYuexiGrant(f.db,owner,{action:'revoke'},1001);
 await invalidateReme({db:f.db,owner,secret,fetcher:async()=>{throw Error('synthetic offline')},clock:()=>1001});
 assert.equal(f.sql.prepare('SELECT state FROM reme_tasks').get().state,'cancelled');
 assert.equal(f.sql.prepare('SELECT delivered FROM reme_revocations').get().delivered,0);
 await invalidateReme({db:f.db,owner,secret,fetcher:f.fetcher,clock:()=>1001});
 assert.equal(f.sql.prepare('SELECT delivered FROM reme_revocations').get().delivered,1);
});
test('synthetic live-cycle harness restores exact original grant without extending the deadline',async()=>{
 for(const mode of ['revoke','expire']){
  const f=await setup();await f.submit();const before=f.sql.prepare('SELECT * FROM yuexi_grants').get();
  const r=await testRemeAuthorization({db:f.db,owner,secret,args:{task_id:jid,mode},enabled:true,fetcher:f.fetcher,clock:()=>f.now});
  assert.equal(r.state,'done');assert.equal(r.authorization_denied,true);assert.equal(f.commits,0);
  const after=f.sql.prepare('SELECT * FROM yuexi_grants').get();
  for(const k of ['expires','limited','enabled','minutes','preference_limited'])assert.equal(after[k],before[k]);
  assert.equal(after.revision,before.revision+2);
 }
});
test('authorization harness never undoes a concurrent owner revocation',async()=>{
 const f=await setup();await f.submit();let changed=false;const fetcher=f.fetcher;
 f.fetcher=async(...args)=>{
  if(!changed&&JSON.parse(args[1].body).phase==='invalidate'){
   changed=true;await setYuexiGrant(f.db,owner,{action:'revoke'},1001);
  }
  return fetcher(...args);
 };
 const r=await testRemeAuthorization({db:f.db,owner,secret,args:{task_id:jid,mode:'revoke'},enabled:true,fetcher:f.fetcher,clock:()=>f.now});
 assert.equal(r.original_grant_restored,false);assert.equal(f.sql.prepare('SELECT enabled FROM yuexi_grants').get().enabled,0);
});
test('fractional timestamps retain at most five seconds without truncating useful lease time',async()=>{
 const f=await setup();f.now=1001.75;await f.submit();await f.run();assert.equal(f.commits,1);
});
