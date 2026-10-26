import {test} from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {DatabaseSync} from 'node:sqlite';
import {sign} from '../lib/control-protocol.mjs';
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
