import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
import {sign} from '../lib/control-protocol.mjs';
import {SERVER_GUIDE} from '../lib/server-guide.generated.mjs';
const sql=new DatabaseSync(':memory:');
sql.exec(readFileSync(new URL('../drizzle/0001_large_devos.sql',import.meta.url),'utf8'));
sql.exec(readFileSync(new URL('../drizzle/0002_cynical_shriek.sql',import.meta.url),'utf8'));
test.beforeEach(()=>sql.exec('DELETE FROM control_jobs; DELETE FROM rules_sessions;'));
const environment={MIO_CONTROL_SECRET:'a'.repeat(64),MIO_CONTROL_OWNER_EMAIL:'owner@example.test',DB:{prepare(query){let values=[];return {bind(...v){values=v;return this;},async first(){return sql.prepare(query).get(...values)??null;},async run(){return {meta:{changes:Number(sql.prepare(query).run(...values).changes)}};}};}}};
globalThis.__mioTestEnvironment=environment;
let source=readFileSync(new URL('../lib/control-server.ts',import.meta.url),'utf8')
  .replace("import {env} from 'cloudflare:workers';","const env=globalThis.__mioTestEnvironment;")
  .replace("'./control-protocol.mjs'",JSON.stringify(new URL('../lib/control-protocol.mjs',import.meta.url).href))
  .replace("'./server-guide.generated.mjs'",JSON.stringify(new URL('../lib/server-guide.generated.mjs',import.meta.url).href))
  .replace("'./rules-protocol.mjs'",JSON.stringify(new URL('../lib/rules-protocol.mjs',import.meta.url).href))
  .replace("import {json,readBody} from './mio-server';","const json=(v,status=200)=>Response.json(v,{status});const readBody=async r=>r.text();");
source=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText;
const {controlTool,machine,rulesTool}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const owner=new Request('https://test/mcp',{headers:{'oai-authenticated-user-id':'owner-site-id','oai-authenticated-user-email':environment.MIO_CONTROL_OWNER_EMAIL}});
async function accept(request=owner){const g=await rulesTool(request,'get_server_rules',{});return rulesTool(request,'accept_server_rules',{reading_token:g.reading_token,policy_version:g.policy_version,agreement:'我已阅读并同意遵守当前规则'});}
async function callMachine(kind,extra={},valid=true){const body={schema_version:1,server_id:'singapore-cloud',nonce:crypto.randomUUID(),...extra};const raw=JSON.stringify(body);const stamp=String(Math.floor(Date.now()/1000));return machine(new Request('https://test/api/control/'+kind,{method:'POST',headers:{'x-mio-control-timestamp':stamp,'x-mio-control-signature':valid?await sign(environment.MIO_CONTROL_SECRET,'mio-control-request-v1\n'+stamp+'\nPOST\n/api/control/'+kind+'\n'+raw):'0'.repeat(64)},body:raw}),kind);}
test('owner queue, deduplication, atomic lease, signed ack, private result',async()=>{
  const args={access_token:(await accept()).access_token,request_key:'integration_job_0001',command:'printf test'};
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
  assert.equal((await controlTool(owner,'get_server_job_result',{access_token:args.access_token,job_id:queued.job_id})).result.stdout,'test');
  const otherId=new Request('https://test/mcp',{headers:{'oai-authenticated-user-id':'other-id','oai-authenticated-user-email':environment.MIO_CONTROL_OWNER_EMAIL}});
  await assert.rejects(()=>controlTool(otherId,'get_server_job_result',{access_token:args.access_token,job_id:queued.job_id}),/rules_acceptance_required/);
  const otherToken=(await accept(otherId)).access_token;
  await assert.rejects(()=>controlTool(otherId,'get_server_job_result',{access_token:otherToken,job_id:queued.job_id}),/job_not_found/);
});
test('machine identity and another visitor cannot enqueue commands',async()=>{
  const args={request_key:'integration_job_0002',command:'true'};
  for(const req of [new Request('https://test/mcp'),new Request('https://test/mcp',{headers:{'oai-authenticated-user-id':'other','oai-authenticated-user-email':'other@example.test'}})])await assert.rejects(()=>controlTool(req,'execute_server_command',args),/owner_required/);
});
test('expired pending jobs are not executed; queue bounded',async()=>{
  const access_token=(await accept()).access_token;
  await controlTool(owner,'execute_server_command',{access_token,request_key:'integration_expired',command:'true'});
  sql.exec("UPDATE control_jobs SET expires_at=0 WHERE request_key='integration_expired'");
  assert.equal((await (await callMachine('poll')).json()).job,null);
  for(let i=0;i<10;i++)await controlTool(owner,'execute_server_command',{access_token,request_key:'integration_bound_'+i,command:'true'});
  await assert.rejects(()=>controlTool(owner,'execute_server_command',{access_token,request_key:'integration_bound_over',command:'true'}),/queue_full/);
});
test('all protected operations fail closed without acceptance; guide stays readable',async()=>{
  for(const [name,args] of [['execute_server_command',{request_key:'unaccepted_000000',command:'true'}],['read_server_file',{request_key:'unaccepted_000001',path:'/tmp/test'}],['write_server_file',{request_key:'unaccepted_000002',path:'/tmp/test',content:'x',expected_sha256:'absent'}],['get_server_job_result',{job_id:crypto.randomUUID()}]]){
    await assert.rejects(()=>controlTool(owner,name,args),/rules_acceptance_required/);
    await assert.rejects(()=>controlTool(owner,name,{...args,access_token:'0'.repeat(64)}),/rules_acceptance_required/);
  }
  assert.equal(sql.prepare('SELECT count(*) AS n FROM control_jobs').get().n,0);
  const g=await rulesTool(owner,'get_server_rules',{});assert.ok(g.documents.length>=5);assert.equal(g.acceptance_required,true);
  await assert.rejects(()=>rulesTool(new Request('https://test'), 'get_server_rules',{}),/owner_required/);
});
test('acceptance requires exact agreement, current version and a fresh owner-bound reading',async()=>{
  const g=await rulesTool(owner,'get_server_rules',{});
  const a={reading_token:g.reading_token,policy_version:g.policy_version,agreement:'我已阅读并同意遵守当前规则'};
  await assert.rejects(()=>rulesTool(owner,'accept_server_rules',{...a,agreement:'不同意'}),/rules_explicit_agreement_required/);
  await assert.rejects(()=>rulesTool(owner,'accept_server_rules',{...a,policy_version:'old'}),/rules_version_changed/);
  const other=new Request('https://test',{headers:{'oai-authenticated-user-id':'different','oai-authenticated-user-email':environment.MIO_CONTROL_OWNER_EMAIL}});
  await assert.rejects(()=>rulesTool(other,'accept_server_rules',a),/rules_reading_expired_or_consumed/);
  const grant=await rulesTool(owner,'accept_server_rules',a);assert.equal(grant.expires_at-sql.prepare('SELECT accepted_at FROM rules_sessions').get().accepted_at,3600);
  await assert.rejects(()=>rulesTool(owner,'accept_server_rules',a),/rules_reading_expired_or_consumed/);
  const stored=JSON.stringify(sql.prepare('SELECT * FROM rules_sessions').all());assert.ok(!stored.includes(grant.access_token));assert.ok(!stored.includes(g.reading_token));
});
test('expired readings and grants fail; queued jobs cannot outlive acceptance',async()=>{
  const g=await rulesTool(owner,'get_server_rules',{});sql.exec('UPDATE rules_sessions SET expires_at=0');
  await assert.rejects(()=>rulesTool(owner,'accept_server_rules',{reading_token:g.reading_token,policy_version:g.policy_version,agreement:'我已阅读并同意遵守当前规则'}),/rules_reading_expired_or_consumed/);
  const access_token=(await accept()).access_token;
  const j=await controlTool(owner,'execute_server_command',{access_token,request_key:'grant_expiry_job_01',command:'true'});
  sql.exec('UPDATE rules_sessions SET expires_at=0');
  await assert.rejects(()=>controlTool(owner,'read_server_file',{access_token,request_key:'grant_expiry_read_01',path:'/tmp/test'}),/rules_acceptance_required/);
  assert.equal((await (await callMachine('poll')).json()).job,null);
  assert.equal(sql.prepare('SELECT status FROM control_jobs WHERE job_id=?').get(j.job_id).status,'rejected');
});
test('policy changes revoke existing grants and pending jobs; new acceptance restores access',async()=>{
  const access_token=(await accept()).access_token;
  const j=await controlTool(owner,'execute_server_command',{access_token,request_key:'policy_change_job_01',command:'true'});
  const oldHash=SERVER_GUIDE.policy_sha256,oldVersion=SERVER_GUIDE.policy_version;
  try{
    SERVER_GUIDE.policy_sha256='f'.repeat(64);SERVER_GUIDE.policy_version='sha256:'+SERVER_GUIDE.policy_sha256;
    await assert.rejects(()=>controlTool(owner,'execute_server_command',{access_token,request_key:'policy_change_job_02',command:'true'}),/rules_version_changed/);
    assert.equal((await (await callMachine('poll')).json()).job,null);
    assert.equal(sql.prepare('SELECT status FROM control_jobs WHERE job_id=?').get(j.job_id).status,'rejected');
    const next=(await accept()).access_token;
    const newJob=await controlTool(owner,'execute_server_command',{access_token:next,request_key:'policy_new_job_0001',command:'true'});
    assert.equal((await (await callMachine('poll')).json()).job.job_id,newJob.job_id);
  }finally{SERVER_GUIDE.policy_sha256=oldHash;SERVER_GUIDE.policy_version=oldVersion;}
});
