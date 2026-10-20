import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
import {sign} from '../lib/control-protocol.mjs';
const sql=new DatabaseSync(':memory:');
sql.exec(readFileSync(new URL('../drizzle/0001_large_devos.sql',import.meta.url),'utf8'));
const environment={MIO_CONTROL_SECRET:'a'.repeat(64),MIO_CONTROL_OWNER_EMAIL:'owner@example.test',DB:{prepare(query){let values=[];return {bind(...v){values=v;return this;},async first(){return sql.prepare(query).get(...values)??null;},async run(){return {meta:{changes:Number(sql.prepare(query).run(...values).changes)}};}};}}};
globalThis.__mioTestEnvironment=environment;
let source=readFileSync(new URL('../lib/control-server.ts',import.meta.url),'utf8')
  .replace("import {env} from 'cloudflare:workers';","const env=globalThis.__mioTestEnvironment;")
  .replace("'./control-protocol.mjs'",JSON.stringify(new URL('../lib/control-protocol.mjs',import.meta.url).href))
  .replace("import {json,readBody} from './mio-server';","const json=(v,status=200)=>Response.json(v,{status});const readBody=async r=>r.text();");
source=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText;
const {controlTool,machine}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const owner=new Request('https://test/mcp',{headers:{'oai-authenticated-user-id':'owner-site-id','oai-authenticated-user-email':environment.MIO_CONTROL_OWNER_EMAIL}});
async function callMachine(kind,extra={},valid=true){const body={schema_version:1,server_id:'singapore-cloud',nonce:crypto.randomUUID(),...extra};const raw=JSON.stringify(body);const stamp=String(Math.floor(Date.now()/1000));return machine(new Request('https://test/api/control/'+kind,{method:'POST',headers:{'x-mio-control-timestamp':stamp,'x-mio-control-signature':valid?await sign(environment.MIO_CONTROL_SECRET,'mio-control-request-v1\n'+stamp+'\nPOST\n/api/control/'+kind+'\n'+raw):'0'.repeat(64)},body:raw}),kind);}
test('owner queue, deduplication, atomic lease, signed ack, private result',async()=>{
  const args={request_key:'integration_job_0001',command:'printf test'};
  const queued=await controlTool(owner,'execute_server_command',args);
  assert.equal((await controlTool(owner,'execute_server_command',args)).job_id,queued.job_id);
  await assert.rejects(()=>controlTool(owner,'execute_server_command',{...args,command:'different'}),/request_key_conflict/);
  assert.equal((await callMachine('poll',{},false)).status,401);
  const polled=await callMachine('poll');assert.equal(polled.status,200);const body=await polled.text();const lease=JSON.parse(body);
  assert.equal(polled.headers.get('x-mio-control-signature'),await sign(environment.MIO_CONTROL_SECRET,'mio-control-response-v1\n'+lease.nonce+'\n'+body));
  assert.equal(lease.job.job_id,queued.job_id);assert.equal(lease.job.payload.as_root,false);
  assert.equal((await (await callMachine('poll')).json()).job,null);
  const result={status:'succeeded',exit_code:0,stdout:'test',stderr:'',truncated:false,started_at:1,finished_at:2,data:null};
  const ack={job_id:lease.job.job_id,lease_token:lease.job.lease_token,payload_sha256:lease.job.payload_sha256,result};
  assert.equal((await (await callMachine('ack',{...ack,lease_token:'b'.repeat(64)})).json()).accepted,false);
  assert.equal((await (await callMachine('ack',ack)).json()).accepted,true);
  assert.equal((await (await callMachine('ack',ack)).json()).accepted,true);
  assert.equal((await controlTool(owner,'get_server_job_result',{job_id:queued.job_id})).result.stdout,'test');
  const otherId=new Request('https://test/mcp',{headers:{'oai-authenticated-user-id':'other-id','oai-authenticated-user-email':environment.MIO_CONTROL_OWNER_EMAIL}});
  await assert.rejects(()=>controlTool(otherId,'get_server_job_result',{job_id:queued.job_id}),/job_not_found/);
});
test('machine identity and another visitor cannot enqueue commands',async()=>{
  const args={request_key:'integration_job_0002',command:'true'};
  for(const req of [new Request('https://test/mcp'),new Request('https://test/mcp',{headers:{'oai-authenticated-user-id':'other','oai-authenticated-user-email':'other@example.test'}})])await assert.rejects(()=>controlTool(req,'execute_server_command',args),/owner_required/);
});
test('expired pending jobs are not executed; queue bounded',async()=>{
  await controlTool(owner,'execute_server_command',{request_key:'integration_expired',command:'true'});
  sql.exec("UPDATE control_jobs SET expires_at=0 WHERE request_key='integration_expired'");
  assert.equal((await (await callMachine('poll')).json()).job,null);
  for(let i=0;i<10;i++)await controlTool(owner,'execute_server_command',{request_key:'integration_bound_'+i,command:'true'});
  await assert.rejects(()=>controlTool(owner,'execute_server_command',{request_key:'integration_bound_over',command:'true'}),/queue_full/);
});
