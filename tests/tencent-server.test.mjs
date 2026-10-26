import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {DatabaseSync} from 'node:sqlite';
import {sign,verify,sha} from '../lib/control-protocol.mjs';
import {SERVER_ID} from '../lib/tencent-protocol.mjs';
const sql=new DatabaseSync(':memory:');
const db={prepare(q){let values=[];return {bind(...v){values=v;return this},async run(){return {meta:{changes:Number(sql.prepare(q).run(...values).changes)}}},async first(){return sql.prepare(q).get(...values)||null},async all(){return {results:sql.prepare(q).all(...values)}}};}};
const secret='test-secret-123456789012345678901234567890';
globalThis.__tencentTestEnv={DB:db,TENCENT_CONTROL_SECRET:secret};
const built=await build({entryPoints:['lib/tencent-server.ts'],bundle:true,write:false,platform:'node',format:'esm',plugins:[{name:'stubs',setup(b){
 b.onResolve({filter:/^cloudflare:workers$/},()=>({path:'env',namespace:'stub'}));
 b.onResolve({filter:/control-server$/},()=>({path:'actor',namespace:'stub'}));
 b.onLoad({filter:/.*/,namespace:'stub'},a=>({contents:a.path==='env'?'export const env=globalThis.__tencentTestEnv;':"export async function actor(request){if(request.headers.get('x-test-owner')!=='owner')throw Error('owner_required');return 'test-owner';}",loader:'js'}));
}}]});
const api=await import('data:text/javascript;base64,'+Buffer.from(built.outputFiles[0].text).toString('base64'));
const owner=new Request('https://mio-core-control.bushymoose16.chatgpt.site/mcp',{headers:{'x-test-owner':'owner'}});
async function poll(ack=null){
 const nonce=crypto.randomUUID(),ts=String(Math.floor(Date.now()/1000));
 const raw=JSON.stringify({server_id:SERVER_ID,nonce,snapshot:{collected_at:Number(ts),uptime_seconds:10,memory_total_bytes:4e9,memory_available_bytes:3e9,disk_total_bytes:6e10,disk_free_bytes:5e10,services:{'memory-core':'active',cloudflared:'active','tencent-chatgpt-agent':'active'}},ack});
 const r=await api.tencentMachine(new Request('https://test/api/tencent/agent',{method:'POST',body:raw,headers:{'x-tencent-timestamp':ts,'x-tencent-signature':await sign(secret,'tencent-request-v1\n'+ts+'\n'+raw)}}));
 return {response:r,data:await r.json()};
}
test('owner identity, approval gate, one-time lease and authenticated receipt',async()=>{
 await assert.rejects(api.tencentTool(new Request('https://test'),'get_tencent_server_status',{}));
 const pending=await api.tencentTool(owner,'execute_tencent_server_command',{command:'touch /tmp/change',request_key:'test_modify_123456',approval_description:'内容：创建测试文件；目的：核对审批流程；影响：只写入测试文件，不重启服务。'});
 assert.equal(pending.status,'awaiting_approval');
 assert.equal((await poll()).data.job,null);
 const view=await api.tencentApprovalView(owner);assert.equal(view.length,1);
 const form=new URLSearchParams({job_id:view[0].job_id,csrf:view[0].csrf,csrf_expires:String(view[0].csrf_expires),decision:'approve'});
 const request=()=>new Request('https://test/api/tencent/approve',{method:'POST',body:form,headers:{'x-test-owner':'owner','origin':'https://mio-core-control.bushymoose16.chatgpt.site','sec-fetch-site':'same-origin','content-type':'application/x-www-form-urlencoded'}});
 await api.tencentDecide(request());await assert.rejects(api.tencentDecide(request()));
 const lease=(await poll()).data.job;assert.equal(lease.job_id,pending.job_id);
 assert.equal((await poll()).data.job,null);
 const result={status:'succeeded',exit_code:0,stdout:'ok',stderr:'',truncated:false,started_at:1,finished_at:2};
 assert.equal((await poll({job_id:lease.job_id,lease_token:'0'.repeat(64),result})).response.status,400);
 assert.equal((await poll({job_id:lease.job_id,lease_token:lease.lease_token,result})).data.accepted,true);
 assert.equal((await api.tencentTool(owner,'get_tencent_server_job_result',{job_id:lease.job_id})).status,'succeeded');
 assert.equal((await api.tencentTool(owner,'get_tencent_server_status',{})).stale,false);
});
test('read allowlist deduplication and forged agent request',async()=>{
 const args={command:'uptime',request_key:'test_read_12345678'};
 const job=await api.tencentTool(owner,'execute_tencent_server_command',args);
 assert.equal((await api.tencentTool(owner,'execute_tencent_server_command',args)).job_id,job.job_id);
 await assert.rejects(api.tencentTool(owner,'execute_tencent_server_command',{...args,command:'whoami'}));
 assert.equal((await api.tencentMachine(new Request('https://test/api/tencent/agent',{method:'POST',body:'{}'}))).status,401);
});
test('reverse command dispatch respects human approval and never repeats a leased job',async()=>{
 const before=globalThis.fetch;let submits=0;const jobs=new Map();
 globalThis.__tencentTestEnv.TENCENT_CONNECTION_MODE='reverse-control';
 globalThis.fetch=async(url,o)=>{
  const path=new URL(url).pathname,h=o.headers;
  assert.ok(await verify(secret,'tencent-job-request-v1\n'+o.method+'\n'+path+'\n'+h['x-control-timestamp']+'\n'+h['x-control-nonce']+'\n'+await sha(o.body??''),h['x-control-signature']));
  let data;
  if(o.method==='POST'){
   const job=JSON.parse(o.body);submits++;jobs.set(job.job_id,job);
   data={server_id:SERVER_ID,job_id:job.job_id,accepted:true};
  }else{
   const job=jobs.get(path.slice(6));data={server_id:SERVER_ID,job_id:job.job_id,status:'succeeded',payload_sha256:job.payload_sha256,result:{status:'succeeded',exit_code:0,stdout:'verified',stderr:'',truncated:false,started_at:1,finished_at:2}};
  }
  const raw=JSON.stringify(data);return new Response(raw,{headers:{'x-control-signature':await sign(secret,'tencent-job-response-v1\n'+h['x-control-nonce']+'\n'+raw)}});
 };
 try{
  const args={command:'id',request_key:'reverse_read_1234567'};
  const read=await api.tencentTool(owner,'execute_tencent_server_command',args);assert.equal(read.status,'leased');assert.equal(submits,1);
  await api.tencentTool(owner,'execute_tencent_server_command',args);assert.equal(submits,1);
  assert.equal((await api.tencentTool(owner,'get_tencent_server_job_result',{job_id:read.job_id})).status,'succeeded');
  const mutation=await api.tencentTool(owner,'execute_tencent_server_command',{command:'printf approved',as_root:true,request_key:'reverse_root_1234567',approval_description:'内容：输出测试文字；目的：验证管理员审批；影响：仅输出文字，不修改文件或重启服务。'});
  assert.equal(mutation.status,'awaiting_approval');assert.equal(submits,1);
  const row=(await api.tencentApprovalView(owner)).find(r=>r.job_id===mutation.job_id);
  const form=new URLSearchParams({job_id:row.job_id,csrf:row.csrf,csrf_expires:String(row.csrf_expires),decision:'approve'});
  await api.tencentDecide(new Request('https://test/api/tencent/approve',{method:'POST',body:form,headers:{'x-test-owner':'owner','origin':'https://mio-core-control.bushymoose16.chatgpt.site','sec-fetch-site':'same-origin','content-type':'application/x-www-form-urlencoded'}}));
  assert.equal(submits,2);assert.equal(jobs.get(mutation.job_id).approved,true);assert.equal(jobs.get(mutation.job_id).payload.as_root,true);
  assert.equal((await poll()).response.status,410);
 }finally{globalThis.fetch=before;delete globalThis.__tencentTestEnv.TENCENT_CONNECTION_MODE;}
});
function temporaryRequest(view,extra={}){
 const body=new URLSearchParams({version:view.version,csrf:view.csrf,csrf_expires:String(view.csrf_expires),decision:'enable',minutes:'30',confirm_all:'yes',...extra});
 return new Request('https://test/api/tencent/temporary',{method:'POST',body,headers:{'x-test-owner':'owner','origin':'https://mio-core-control.bushymoose16.chatgpt.site','sec-fetch-site':'same-origin','content-type':'application/x-www-form-urlencoded'}});
}
test('Tencent temporary authorization is off by default and requires owner, CSRF and explicit valid duration',async()=>{
 globalThis.__tencentTestEnv.TENCENT_CONNECTION_MODE='reverse-control';
 const view=await api.tencentTemporaryView(owner);assert.equal(view.temporary,null);
 for(const extra of [{minutes:'0'},{minutes:'1441'},{minutes:'1.5'},{confirm_all:''},{csrf:'0'.repeat(64)}])await assert.rejects(api.tencentDecideTemporary(temporaryRequest(view,extra)));
 const cross=temporaryRequest(view);cross.headers.set('origin','https://evil.test');await assert.rejects(api.tencentDecideTemporary(cross));
 const other=temporaryRequest(view);other.headers.set('x-test-owner','other');await assert.rejects(api.tencentDecideTemporary(other));
 assert.equal((await api.tencentTemporaryView(owner)).temporary,null);
 delete globalThis.__tencentTestEnv.TENCENT_CONNECTION_MODE;
});
test('temporary window covers new explicit root operations; close revokes unleased jobs but keeps leased jobs and existing approvals',async()=>{
 const before=globalThis.fetch;globalThis.__tencentTestEnv.TENCENT_CONNECTION_MODE='reverse-control';
 globalThis.fetch=async(url,o)=>{const raw=JSON.stringify({server_id:SERVER_ID,job_id:JSON.parse(o.body).job_id,accepted:true});return new Response(raw,{headers:{'x-control-signature':await sign(secret,'tencent-job-response-v1\n'+o.headers['x-control-nonce']+'\n'+raw)}});};
 try{
  const prior=await api.tencentTool(owner,'execute_tencent_server_command',{command:'printf before',request_key:'temp_before_123456',approval_description:'内容：输出测试文字；目的：核对原有审批；影响：仅测试输出，不修改文件或重启服务。'});
  assert.equal(prior.status,'awaiting_approval');
  const off=await api.tencentTemporaryView(owner);await api.tencentDecideTemporary(temporaryRequest(off));
  await assert.rejects(api.tencentDecideTemporary(temporaryRequest(off)));
  const active=await api.tencentTemporaryView(owner);assert.ok(active.temporary);
  const args={command:'printf temporary',as_root:true,request_key:'temp_running_123456',approval_description:'内容：输出测试文字；目的：核对临时授权；影响：仅测试输出，不修改文件或重启服务。'};
  const running=await api.tencentTool(owner,'execute_tencent_server_command',args);assert.equal(running.status,'leased');
  const waiting=await api.tencentTool(owner,'execute_tencent_server_command',{...args,request_key:'temp_waiting_123456'});
  sql.prepare("UPDATE tencent_jobs SET status='pending' WHERE job_id=?").run(waiting.job_id);
  await api.tencentDecideTemporary(temporaryRequest(active,{decision:'disable'}));
  await assert.rejects(api.tencentDecideTemporary(temporaryRequest(active,{decision:'disable'})));
  assert.equal((await api.tencentTemporaryView(owner)).temporary,null);
  assert.equal(sql.prepare('SELECT status FROM tencent_jobs WHERE job_id=?').get(waiting.job_id).status,'expired');
  assert.equal(sql.prepare('SELECT status FROM tencent_jobs WHERE job_id=?').get(running.job_id).status,'leased');
  assert.equal(sql.prepare('SELECT status FROM tencent_jobs WHERE job_id=?').get(prior.job_id).status,'awaiting_approval');
  const later=await api.tencentTool(owner,'execute_tencent_server_command',{...args,request_key:'temp_after_1234567'});assert.equal(later.status,'awaiting_approval');
 }finally{globalThis.fetch=before;delete globalThis.__tencentTestEnv.TENCENT_CONNECTION_MODE;}
});
test('temporary expiry and policy updates invalidate unleased work and stale forms',async()=>{
 const before=globalThis.fetch;globalThis.__tencentTestEnv.TENCENT_CONNECTION_MODE='reverse-control';
 globalThis.fetch=async(url,o)=>{const raw=JSON.stringify({server_id:SERVER_ID,job_id:JSON.parse(o.body).job_id,accepted:true});return new Response(raw,{headers:{'x-control-signature':await sign(secret,'tencent-job-response-v1\n'+o.headers['x-control-nonce']+'\n'+raw)}});};
 const args={command:'printf expiry',as_root:true,approval_description:'内容：输出测试文字；目的：核对授权失效；影响：仅测试输出，不修改文件或重启服务。'};
 try{
  let view=await api.tencentTemporaryView(owner);await api.tencentDecideTemporary(temporaryRequest(view,{minutes:'1'}));
  const expiry=await api.tencentTool(owner,'execute_tencent_server_command',{...args,request_key:'temp_expire_123456'});
  sql.prepare("UPDATE tencent_jobs SET status='pending' WHERE job_id=?").run(expiry.job_id);
  sql.prepare('UPDATE tencent_temporary_grants SET expires_at=1').run();
  view=await api.tencentTemporaryView(owner);assert.equal(view.temporary,null);
  assert.equal(sql.prepare('SELECT status FROM tencent_jobs WHERE job_id=?').get(expiry.job_id).status,'expired');
  await api.tencentDecideTemporary(temporaryRequest(view));
  const changed=await api.tencentTool(owner,'execute_tencent_server_command',{...args,request_key:'temp_policy_123456'});
  sql.prepare("UPDATE tencent_jobs SET status='pending' WHERE job_id=?").run(changed.job_id);
  const stale=await api.tencentTemporaryView(owner);
  globalThis.__tencentTestEnv.TENCENT_POLICY_REVISION='new-policy-test';
  assert.equal((await api.tencentTemporaryView(owner)).temporary,null);
  assert.equal(sql.prepare('SELECT status FROM tencent_jobs WHERE job_id=?').get(changed.job_id).status,'expired');
  await assert.rejects(api.tencentDecideTemporary(temporaryRequest(stale,{decision:'disable'})));
 }finally{globalThis.fetch=before;delete globalThis.__tencentTestEnv.TENCENT_CONNECTION_MODE;delete globalThis.__tencentTestEnv.TENCENT_POLICY_REVISION;}
});
