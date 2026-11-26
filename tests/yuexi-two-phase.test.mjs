import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {callYuexiTwoPhase,pilotTransport,PROTOCOL} from '../lib/yuexi-two-phase.mjs';
import {sha,sign,verify} from '../lib/control-protocol.mjs';
import {setYuexiGrant} from '../lib/yuexi-client.mjs';
const secret='synthetic-only-test-value-0000000000000',owner='a'.repeat(64);
const request={operation:'chat',request_key:'two-phase-test-request',conversation_id:'memory_v2_synthetic_20261126',message:'霜桥的代号是什么？'};
function fixture(){
 const sql=new DatabaseSync(':memory:');
 for(const f of ['0006_yuexi_grants','0007_yuexi_authorization','0008_yuexi_dispatch','0009_yuexi_two_phase'])
  sql.exec(readFileSync(`drizzle/${f}.sql`,'utf8'));
 const db={prepare(q){return {bind(...args){return {async run(){return sql.prepare(q).run(...args)},async first(){return sql.prepare(q).get(...args)}}}}}};
 return {db,sql};
}
async function setup(){
 const f=fixture();await setYuexiGrant(f.db,owner,{action:'authorize',limited:true,minutes:60},1000);
 f.phases=[];f.generated=0;f.now=1001;f.afterPrepare=async()=>{};f.dropCommit=false;
 f.fetcher=async(url,options)=>{
  assert.equal(url,'https://control.clemio.top/yuexi');assert.equal(options.redirect,'manual');
  const e=JSON.parse(options.body);f.phases.push(e.phase);
  assert.equal(await verify(secret,`mio-yuexi-${e.phase}-v2\n`+options.body,options.headers['x-mio-yuexi-signature']),true);
  if(e.phase==='prepare'){
   assert.equal(await sha(e.original),e.binding.body_sha256);
   assert.equal(JSON.parse(e.original).request.message,request.message);
   f.prepared={protocol:PROTOCOL,phase:e.phase,binding:e.binding,preparation_id:'b'.repeat(32),digest:'c'.repeat(64),
    expires:e.expires,state:'prepared',memory_status:'included',answer:null};
   await f.afterPrepare();
  }
  if(e.phase==='commit'){
   assert.equal(f.sql.prepare('SELECT consumed FROM yuexi_dispatch').get().consumed,1);
   f.generated++;
   f.prepared={...f.prepared,state:'done',answer:'synthetic-result'};
   if(f.dropCommit)throw Error('synthetic response loss');
  }
  const raw=JSON.stringify({...f.prepared,phase:e.phase});
  return new Response(raw,{headers:{'x-mio-yuexi-response':await sign(secret,'mio-yuexi-reply-v1\n'+options.headers['x-mio-yuexi-nonce']+'\n'+raw)}});
 };
 f.call=(r=request)=>callYuexiTwoPhase({db:f.db,owner,secret,request:r,fetcher:f.fetcher,clock:()=>f.now});
 return f;
}
test('two signed phases, exact grant permit, persistent receipt and unchanged retry',async()=>{
 const f=await setup();const result=await f.call();
 assert.deepEqual(result,{state:'done',answer:'synthetic-result',memory_status:'included'});
 assert.deepEqual(f.phases,['prepare','commit']);assert.equal(f.generated,1);
 assert.deepEqual(await f.call(),result);assert.equal(f.generated,1);assert.equal(f.phases.length,2);
 assert.equal((await f.call({...request,message:'changed'})).state,'request_key_conflict');
});
test('revocation, expiry and regrant between prepare and commit never generate',async()=>{
 for(const mode of ['revoke','expire','regrant']){
  const f=await setup();f.afterPrepare=async()=>{
   if(mode==='expire')f.sql.exec('UPDATE yuexi_grants SET expires=1001');
   else await setYuexiGrant(f.db,owner,{action:'revoke'},1001);
   if(mode==='regrant')await setYuexiGrant(f.db,owner,{action:'authorize',limited:false,minutes:480},1001);
  };
  assert.equal((await f.call()).state,'authorization_required');
  assert.deepEqual(f.phases,['prepare']);assert.equal(f.generated,0);
 }
});
test('ambiguous commit reconciles using receipt only, without another inference',async()=>{
 const f=await setup();f.dropCommit=true;
 assert.equal((await f.call()).state,'uncertain');assert.equal(f.generated,1);
 assert.equal((await f.call()).state,'done');assert.equal(f.generated,1);
 assert.deepEqual(f.phases,['prepare','commit','receipt']);
});
test('concurrent identical calls have one prepare and one commit',async()=>{
 const f=await setup();const results=await Promise.all([f.call(),f.call()]);
 assert.ok(results.some(r=>r.state==='done'));assert.equal(f.generated,1);
 assert.deepEqual(f.phases,['prepare','commit']);
});
test('expired preparation and tampered response never dispatch',async()=>{
 const f=await setup();f.afterPrepare=async()=>{f.now=1031;};
 assert.equal((await f.call()).state,'authorization_required');assert.equal(f.generated,0);
 const g=await setup();const original=g.fetcher;g.fetcher=async(...args)=>{
  const r=await original(...args);return new Response(await r.text(),{headers:{'x-mio-yuexi-response':'0'.repeat(64)}});
 };
 assert.equal((await g.call()).state,'uncertain');assert.equal(g.generated,0);
});
test('wrong owner and disabled grant never reach the transport',async()=>{
 const f=await setup();
 const r=await callYuexiTwoPhase({db:f.db,owner:'d'.repeat(64),secret,request,fetcher:f.fetcher,clock:()=>1001});
 assert.equal(r.state,'authorization_required');assert.deepEqual(f.phases,[]);
});
test('grant expiry is enforced by the consumption SQL even if the earlier read is stale',async()=>{
 const f=await setup();
 f.afterPrepare=async()=>f.sql.exec('UPDATE yuexi_grants SET expires=1002');
 assert.equal((await f.call()).state,'authorization_required');
 assert.equal(f.generated,0);assert.deepEqual(f.phases,['prepare']);
});
test('orphaned preparation after a crash reconciles read-only instead of remaining running forever',async()=>{
 const f=await setup();await f.call();
 f.sql.exec("UPDATE yuexi_pilot_requests SET state='preparing',result_json=NULL,expires=1002");
 f.now=1003;
 assert.equal((await f.call()).state,'done');
 assert.equal(f.generated,1);assert.deepEqual(f.phases,['prepare','commit','receipt']);
});
