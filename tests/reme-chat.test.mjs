import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {remeChat} from '../lib/reme-chat.mjs';
import {setYuexiGrant} from '../lib/yuexi-client.mjs';
import {sign} from '../lib/control-protocol.mjs';
const owner='a'.repeat(64),secret='chat-test-value-000000000000000000000';
async function fixture(){
 const sql=new DatabaseSync(':memory:');
 for(const n of ['0006_yuexi_grants','0007_yuexi_authorization','0008_yuexi_dispatch','0010_reme_tasks','0011_reme_chat'])sql.exec(readFileSync('drizzle/'+n+'.sql','utf8'));
 const db={prepare(q){return {bind(...v){return {async first(){return sql.prepare(q).get(...v)},async run(){return sql.prepare(q).run(...v)}}}}}};
 await setYuexiGrant(db,owner,{action:'authorize',limited:false,minutes:480},1000);
 const f={sql,db,now:1001,commits:0,phases:[],afterPrepare:async()=>{},state:'queued'};
 f.fetcher=async(url,o)=>{
  const e=JSON.parse(o.body);f.phases.push(e.phase);if(e.phase==='submit'){f.scope=e.scope;}let r={protocol:e.protocol,owner,phase:e.phase,state:f.state,task_id:'b'.repeat(32),scope:f.scope||'read',step:0,calls:[],model_attempts:f.commits,answer:f.state==='done'?'你好':null};
  if(e.phase==='submit')assert.match(e.question,/^\[REME_CHAT_V1\]/);
  if(e.phase==='prepare'){r={...r,state:'prepared',preparation_id:'c'.repeat(32),digest:'d'.repeat(64),expires:f.now+25};await f.afterPrepare();}
  if(e.phase==='commit'){f.commits++;f.state='done';r.state='running';}
  const raw=JSON.stringify(r);return new Response(raw,{headers:{'x-mio-yuexi-response':await sign(secret,'mio-yuexi-reply-v1\n'+o.headers['x-mio-yuexi-nonce']+'\n'+raw)}});
 };
 f.request={operation:'chat',conversation_id:'chat-session-001',request_key:'chat-request-001',message:'你好'};
 f.call=extra=>remeChat({db,owner,secret,request:f.request,fetcher:f.fetcher,clock:()=>f.now,sleep:async ms=>{f.now+=ms/1000},...extra});return f;
}
test('ordinary greeting completes without retrieval; same-key retry never generates',async()=>{
 const f=await fixture();const r=await f.call();assert.equal(r.state,'done');assert.equal(r.memory_status,'not_run');assert.equal(r.metrics.model_calls,1);assert.equal(JSON.parse(r.answer).analysis,'你好');
 assert.deepEqual(await f.call(),r);assert.equal(f.commits,1);
 assert.equal((await f.call({request:{...f.request,message:'另一句话'}})).state,'request_key_conflict');
});
test('chat orchestrator rechecks revocation between prepare and commit',async()=>{
 const f=await fixture();f.afterPrepare=()=>setYuexiGrant(f.db,owner,{action:'revoke'},1001);
 assert.equal((await f.call()).state,'authorization_required');assert.equal(f.commits,0);
});
test('another in-flight caller only observes and never takes over the runner',async()=>{
 const f=await fixture();const {sha,canonical}=await import('../lib/control-protocol.mjs');
 f.sql.prepare("INSERT INTO yuexi_chat_runs(owner,request_key,conversation,digest,state,created) VALUES(?,?,?,?,'running',1001)").run(owner,f.request.request_key,f.request.conversation_id,await sha(canonical(f.request)));
 assert.equal((await f.call()).state,'running');assert.equal(f.commits,0);assert.deepEqual(f.phases,[]);
});

test('formal write scope needs both enabled mode and an explicit current request',async()=>{
 for(const [message,enabled,expected] of [['请记住这条项目约定：不自动提取普通聊天。',true,'write'],['请记住这条项目约定。',false,'read'],['请解释“请记住”是什么意思。',true,'read'],['普通聊天，不要保存记忆。',true,'read']]){
  const f=await fixture();const r=await f.call({writeEnabled:enabled,request:{...f.request,message}});assert.equal(r.state,'done');assert.equal(f.scope,expected);assert.equal(f.commits,1);
 }
});
