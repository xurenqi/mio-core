import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {mkdtempSync,readFileSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {sign,verify} from '../lib/control-protocol.mjs';
import {setYuexiGrant} from '../lib/yuexi-client.mjs';
import {runAutoMemory} from '../lib/auto-memory-runner.mjs';
const owner='a'.repeat(64),source='b'.repeat(32),jid='c'.repeat(32);
const secret='synthetic-auto-resume-secret-0000000000';
async function fixture(){
 const dir=mkdtempSync(join(tmpdir(),'auto-resume-'));
 const f={dir,path:join(dir,'state.sqlite'),now:1001,step:0,phases:[],permits:[],lost:false,busy:false,hold:false,notReady:false};
 f.open=()=>{
  f.sql=new DatabaseSync(f.path);
  f.db={
   prepare(sql){let args=[];return {
    bind(...v){args=v;return this},
    async first(){return f.sql.prepare(sql).get(...args)},
    async all(){return {results:f.sql.prepare(sql).all(...args)}},
    async run(){return f.sql.prepare(sql).run(...args)}
   }},
   async batch(stmts){return Promise.all(stmts.map(s=>s.run()))}
  };
 };
 f.open();for(const n of ['0006_yuexi_grants','0007_yuexi_authorization','0008_yuexi_dispatch','0010_reme_tasks'])f.sql.exec(readFileSync('drizzle/'+n+'.sql','utf8'));
 await setYuexiGrant(f.db,owner,{action:'authorize',limited:true,minutes:60},1000);
 f.fetcher=async(url,o)=>{
  const e=JSON.parse(o.body);f.phases.push(e.phase);
  assert.equal(await verify(secret,'mio-yuexi-reme-'+e.phase+'-v1\n'+o.body,o.headers['x-mio-yuexi-signature']),true);
  f.now+=2;
  let r={protocol:e.protocol,owner,phase:e.phase,task_id:jid,scope:'write',step:f.step,state:f.step>=7?'done':'queued',waiting_for_permit:f.step<7&&!f.notReady};
  if(e.phase==='status'&&f.hold)r={...r,state:'running',waiting_for_permit:false};
  if(e.phase==='prepare')r={...r,state:'prepared',preparation_id:'d'.repeat(32),digest:'e'.repeat(64),expires:f.now+25};
  if(e.phase==='commit'){
   f.permits.push(e.permit);assert.equal(e.permit.step,f.step);assert.equal(e.permit.job,jid);assert.ok(e.permit.expires<=f.now+5);
   if(f.lost)throw Error('synthetic lost acknowledgement');
   if(f.busy){f.busy=false;r={...r,state:'busy'}}else{f.step++;r={...r,state:'running',waiting_for_permit:false}}
  }
  const raw=JSON.stringify(r);return new Response(raw,{headers:{'x-mio-yuexi-response':await sign(secret,'mio-yuexi-reply-v1\n'+o.headers['x-mio-yuexi-nonce']+'\n'+raw)}});
 };
 f.run=(sourceTaskId=null)=>runAutoMemory({db:f.db,owner,secret,sourceTaskId,fetcher:f.fetcher,clock:()=>f.now,sleep:async()=>{f.now+=.1}});
 f.close=()=>{f.sql.close();rmSync(dir,{recursive:true,force:true})};return f;
}
test('seven stages persist across time slices and reopened D1, with original task and no cancel',async()=>{
 const f=await fixture();try{
  await f.run(source);assert.ok(f.step>0&&f.step<7);assert.equal(f.sql.prepare('SELECT job_id FROM reme_tasks').get().job_id,jid);
  f.sql.close();f.open();await f.run();await f.run();
  assert.equal(f.step,7);assert.equal(f.sql.prepare('SELECT state FROM reme_tasks').get().state,'done');
  assert.deepEqual(f.permits.map(p=>p.step),[0,1,2,3,4,5,6]);assert.equal(new Set(f.permits.map(p=>p.nonce)).size,7);
  assert.equal(f.phases.filter(x=>x==='submit').length,1);assert.ok(!f.phases.includes('cancel'));
  const count=f.phases.length;await f.run();assert.equal(f.phases.length,count);
 }finally{f.close()}
});
test('uncertain response gets no new key; legacy queued tasks are not adopted',async()=>{
 const f=await fixture();try{
  f.lost=true;await f.run(source);assert.equal(f.permits.length,1);
  f.sql.exec("INSERT INTO reme_tasks SELECT owner,'auto-memory-legacy',payload_sha256,question,scope,epoch,'ffffffffffffffffffffffffffffffff','queued',NULL FROM reme_tasks LIMIT 1");
  const count=f.phases.length;await f.run();assert.equal(f.phases.length,count);assert.equal(f.permits.length,1);
  assert.equal(f.sql.prepare('SELECT state FROM reme_runs').get().state,'uncertain');
 }finally{f.close()}
});
test('only explicit busy can get a fresh permit in a later batch; revocation prevents continuation',async()=>{
 const f=await fixture();try{
  f.busy=true;await f.run(source);assert.equal(f.step,0);assert.equal(f.permits.length,1);
  await f.run();assert.ok(f.step>0);assert.equal(f.permits[1].step,0);assert.notEqual(f.permits[0].nonce,f.permits[1].nonce);
  assert.ok(f.sql.prepare('SELECT request_key FROM reme_runs WHERE request_key=?').get('auto-memory-v2-'+source+'-0-busy-1'));
  await setYuexiGrant(f.db,owner,{action:'revoke'},f.now);const count=f.phases.length;await f.run();assert.equal(f.phases.length,count);
 }finally{f.close()}
});
test('running or queued-without-permit only observes; later ready state resumes',async()=>{
 const f=await fixture();try{
  f.hold=true;await f.run(source);assert.equal(f.permits.length,0);
  assert.ok(f.phases.every(p=>['submit','status'].includes(p)));
  f.hold=false;f.notReady=true;await f.run();assert.equal(f.permits.length,0);
  f.notReady=false;await f.run();assert.ok(f.permits.length>0);
 }finally{f.close()}
});

test('question prefix is literal; lookalike wildcard marker cannot be auto-adopted',async()=>{
 const f=await fixture();try{
  f.hold=true;await f.run(source);assert.equal(f.permits.length,0);
  f.sql.prepare('UPDATE reme_tasks SET question=?').run('[YUEXIxAUTOxMEMORYxV1]'+source);
  f.hold=false;const count=f.phases.length;await f.run();assert.equal(f.phases.length,count);
 }finally{f.close()}
});
