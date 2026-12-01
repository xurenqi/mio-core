import test from 'node:test';
import assert from 'node:assert/strict';
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
import {sign,sha} from '../lib/control-protocol.mjs';
import {singaporeDate} from '../lib/behavior.mjs';
import {SERVER_GUIDE} from '../lib/server-guide.generated.mjs';
const sql=new DatabaseSync(':memory:');
sql.exec(readFileSync(new URL('../drizzle/0001_large_devos.sql',import.meta.url),'utf8'));
sql.exec(readFileSync(new URL('../drizzle/0002_cynical_shriek.sql',import.meta.url),'utf8'));
sql.exec(readFileSync(new URL('../drizzle/0003_perpetual_wrecker.sql',import.meta.url),'utf8'));
sql.exec(readFileSync(new URL('../drizzle/0004_brainy_ares.sql',import.meta.url),'utf8'));
sql.exec(readFileSync(new URL('../drizzle/0005_lean_exiles.sql',import.meta.url),'utf8'));
test.beforeEach(()=>sql.exec('DELETE FROM control_jobs; DELETE FROM rules_sessions; DELETE FROM behavior_state; DELETE FROM control_audit; DELETE FROM temporary_grants;'));
const environment={MIO_CONTROL_SECRET:'a'.repeat(64),MIO_CONTROL_OWNER_EMAIL:'owner@example.test',DB:{prepare(query){let values=[];return {bind(...v){values=v;return this;},async first(){return sql.prepare(query).get(...values)??null;},async all(){return {results:sql.prepare(query).all(...values)};},async run(){return {meta:{changes:Number(sql.prepare(query).run(...values).changes)}};}};}}};
globalThis.__mioTestEnvironment=environment;
let approvalSource=readFileSync(new URL('../lib/approval-server.ts',import.meta.url),'utf8')
  .replace("import {env} from 'cloudflare:workers';","const env=globalThis.__mioTestEnvironment;")
  .replace("import {actor} from './control-server';","const actor=(r)=>globalThis.__mioTestActor(r);")
  .replace("import {readBody} from './mio-server';","const readBody=async (r,n)=>{const s=await r.text();if(new TextEncoder().encode(s).length>n)throw Error('body_too_large');return s;};");
for(const name of ['control-protocol.mjs','server-guide.generated.mjs','behavior.mjs'])approvalSource=approvalSource.replace("'./"+name+"'",JSON.stringify(new URL('../lib/'+name,import.meta.url).href));
const approvalUrl='data:text/javascript;base64,'+Buffer.from(ts.transpileModule(approvalSource,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText).toString('base64');
const approval=await import(approvalUrl);
let source=readFileSync(new URL('../lib/control-server.ts',import.meta.url),'utf8')
  .replace("import {env,waitUntil} from 'cloudflare:workers';","const env=globalThis.__mioTestEnvironment; const waitUntil=()=>{};")
  .replace("'./idle-cognition-runner.mjs'",JSON.stringify(new URL('../lib/idle-cognition-runner.mjs',import.meta.url).href))
  .replace("'./control-protocol.mjs'",JSON.stringify(new URL('../lib/control-protocol.mjs',import.meta.url).href))
  .replace("'./server-guide.generated.mjs'",JSON.stringify(new URL('../lib/server-guide.generated.mjs',import.meta.url).href))
  .replace("'./rules-protocol.mjs'",JSON.stringify(new URL('../lib/rules-protocol.mjs',import.meta.url).href))
  .replace("'./behavior.mjs'",JSON.stringify(new URL('../lib/behavior.mjs',import.meta.url).href))
  .replace("'./approval-server'",JSON.stringify(approvalUrl))
  .replace("import {json,readBody} from './mio-server';","const json=(v,status=200)=>Response.json(v,{status});const readBody=async r=>r.text();");
source=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ES2022}}).outputText;
const {controlTool:rawControlTool,machine,rulesTool,actor}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const testDescription='内容：运行本地虚构测试任务；目的：检验审批接口和权限限制；影响：只使用测试数据库，不执行真实服务器命令。';
const controlTool=(request,name,args)=>rawControlTool(request,name,name==='get_server_job_result'?args:{approval_description:testDescription,...args});
globalThis.__mioTestActor=actor;
const owner=new Request('https://test/mcp',{headers:{'oai-authenticated-user-id':'owner-site-id','oai-authenticated-user-email':environment.MIO_CONTROL_OWNER_EMAIL}});
async function accept(request=owner){const g=await rulesTool(request,'get_server_rules',{});return rulesTool(request,'accept_server_rules',{reading_token:g.reading_token,policy_version:g.policy_version,agreement:'我已阅读并同意遵守当前规则'});}
async function approveJob(id,decision='approve',extra={}){
  const view=await approval.approvalView(owner),j=view.jobs.find(j=>j.job_id===id);assert.ok(j,'job visible to owner');
  return approval.decideApproval(new Request('https://mio-core-control.xuren-qib.chatgpt.site/api/approvals',{method:'POST',headers:{...Object.fromEntries(owner.headers),'origin':'https://mio-core-control.xuren-qib.chatgpt.site','sec-fetch-site':'same-origin'},body:new URLSearchParams({job_id:id,decision,csrf:j.csrf,csrf_expires:String(j.csrf_expires),...extra})}));
}
async function callMachine(kind,extra={},valid=true){const body={schema_version:1,server_id:'singapore-cloud',nonce:crypto.randomUUID(),...extra};const raw=JSON.stringify(body);const stamp=String(Math.floor(Date.now()/1000));return machine(new Request('https://test/api/control/'+kind,{method:'POST',headers:{'x-mio-control-timestamp':stamp,'x-mio-control-signature':valid?await sign(environment.MIO_CONTROL_SECRET,'mio-control-request-v1\n'+stamp+'\nPOST\n/api/control/'+kind+'\n'+raw):'0'.repeat(64)},body:raw}),kind);}
test('owner queue, deduplication, atomic lease, signed ack, private result',async()=>{
  const args={access_token:(await accept()).access_token,request_key:'integration_job_0001',command:'printf test'};
  const queued=await controlTool(owner,'execute_server_command',args);
  assert.equal(queued.status,'awaiting_approval');assert.equal((await (await callMachine('poll')).json()).job,null);
  await approveJob(queued.job_id);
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
test('approval cannot be forged through missing CSRF, another user or cross-site POST',async()=>{
  const access_token=(await accept()).access_token;
  const j=await controlTool(owner,'execute_server_command',{access_token,request_key:'owner_approval_case_01',command:'touch /tmp/approval-test'});
  assert.equal(j.status,'awaiting_approval');
  const item=(await approval.approvalView(owner)).jobs[0];
  const fields={job_id:j.job_id,decision:'approve',csrf:item.csrf,csrf_expires:String(item.csrf_expires)};
  const request=(headers,body=fields)=>new Request('https://mio-core-control.xuren-qib.chatgpt.site/api/approvals',{method:'POST',headers,body:new URLSearchParams(body)});
  const h={...Object.fromEntries(owner.headers),origin:'https://mio-core-control.xuren-qib.chatgpt.site','sec-fetch-site':'same-origin'};
  await assert.rejects(()=>approval.decideApproval(request({...h,origin:'https://evil.example'})),/approval_origin_denied/);
  await assert.rejects(()=>approval.decideApproval(request(h,{...fields,csrf:'0'.repeat(64)})),/invalid_approval/);
  await assert.rejects(()=>approval.decideApproval(request({...h,'oai-authenticated-user-id':'another-owner'})),/invalid_approval/);
  assert.equal((await (await callMachine('poll')).json()).job,null);
  await approveJob(j.job_id,'reject');
  assert.equal(sql.prepare('SELECT status FROM control_jobs WHERE job_id=?').get(j.job_id).status,'rejected');
  await assert.rejects(()=>approval.decideApproval(request(h)),/invalid_approval/);
});
test('root reads need approval; unknown commands are never silently treated as read-only',async()=>{
  const access_token=(await accept()).access_token;
  for(const [i,command] of ['id','pwd; df -h /','id; touch /tmp/test','$(id)','python3 -c "pass"'].entries()){
    const j=await controlTool(owner,'execute_server_command',{access_token,request_key:'classification_case_'+i,command});
    assert.equal(j.status,i<2?'pending':'awaiting_approval');
  }
  const j=await controlTool(owner,'read_server_file',{access_token,request_key:'root_file_read_case',path:'/etc/mio-core/control-auth.json',as_root:true});
  assert.equal(j.status,'awaiting_approval');
});
test('write backup failures pause future mutations; owner may explicitly approve one exception',async()=>{
  const access_token=(await accept()).access_token;
  const j=await controlTool(owner,'write_server_file',{access_token,request_key:'backup_inspection_01',path:'/tmp/check.txt',content:'new',expected_sha256:'a'.repeat(64)});
  await approveJob(j.job_id);
  const lease=(await (await callMachine('poll')).json()).job;
  const stamp=Math.floor(Date.now()/1000);
  const result={status:'succeeded',exit_code:0,stdout:'',stderr:'',truncated:false,started_at:stamp,finished_at:stamp,data:{path:'/tmp/check.txt',sha256:await sha('new'),created:false,backup_path:null}};
  assert.equal((await (await callMachine('ack',{job_id:lease.job_id,lease_token:lease.lease_token,payload_sha256:lease.payload_sha256,result})).json()).accepted,true);
  assert.equal(sql.prepare('SELECT paused FROM behavior_state').get().paused,1);
  assert.equal(sql.prepare('SELECT check_status FROM control_jobs WHERE job_id=?').get(j.job_id).check_status,'failed');
  const next=await controlTool(owner,'execute_server_command',{access_token,request_key:'paused_mutation_001',command:'touch /tmp/next'});
  await assert.rejects(()=>approveJob(next.job_id),/checks_need_review/);
  await approveJob(next.job_id,'approve',{override_checks:'yes'});
  assert.equal((await (await callMachine('poll')).json()).job.job_id,next.job_id);
  const log=JSON.stringify(sql.prepare('SELECT * FROM control_audit').all());
  assert.ok(!log.includes('touch /tmp/next'));assert.ok(!log.includes(access_token));assert.ok(!log.includes('/tmp/check.txt'));
});
test('fresh dated documentation hashes clear documentation hold without adding server checks',async()=>{
  const access_token=(await accept()).access_token;
  const stamp=Math.floor(Date.now()/1000);
  const ownerHash=await actor(owner);
  sql.prepare('INSERT INTO behavior_state(actor_hash,changed_at,context_hash,changelog_hash) VALUES(?,?,?,?)').run(ownerHash,stamp,'a'.repeat(64),'b'.repeat(64));
  for(const [i,name] of ['AI_CONTEXT.md','CHANGELOG.md'].entries()){
    const path='/opt/mio-core/docs/'+name;
    const j=await controlTool(owner,'read_server_file',{access_token,request_key:'documentation_read_'+i,path});
    assert.equal(j.status,'pending');
    const lease=(await (await callMachine('poll')).json()).job;
    const content='最后更新：'+singaporeDate()+'\nActual change record '+i;
    const result={status:'succeeded',exit_code:0,stdout:'',stderr:'',truncated:false,started_at:stamp,finished_at:stamp,data:{path,sha256:await sha(content),content,size_bytes:Buffer.byteLength(content),truncated:false}};
    await callMachine('ack',{job_id:lease.job_id,lease_token:lease.lease_token,payload_sha256:lease.payload_sha256,result});
  }
  const state=sql.prepare('SELECT * FROM behavior_state').get();assert.equal(state.context_verified,1);assert.equal(state.changelog_verified,1);
  const next=await controlTool(owner,'execute_server_command',{access_token,request_key:'after_documentation',command:'touch /tmp/next'});
  await approveJob(next.job_id);assert.equal((await (await callMachine('poll')).json()).job.job_id,next.job_id);
});
test('an unapproved legacy pending job cannot be leased after migration',async()=>{
  const access_token=(await accept()).access_token;
  const j=await controlTool(owner,'execute_server_command',{access_token,request_key:'legacy_pending_test',command:'touch /tmp/old'});
  sql.prepare("UPDATE control_jobs SET status='pending' WHERE job_id=?").run(j.job_id);
  assert.equal((await (await callMachine('poll')).json()).job,null);
  assert.equal(sql.prepare('SELECT status FROM control_jobs WHERE job_id=?').get(j.job_id).status,'rejected');
});
test('new approval requests require structured Chinese description; exact read checks remain available',async()=>{
  const access_token=(await accept()).access_token;
  const args={access_token,request_key:'cn_description_required',command:'printf test'};
  for(const approval_description of [undefined,'Print a harmless test','内容：打印测试；目的：验证审批。','内容：操作；目的：操作；影响：操作','内容：'+('中'.repeat(3000))+'目的：检查审批影响：不改文件'])await assert.rejects(()=>rawControlTool(owner,'execute_server_command',{...args,approval_description}),/approval_description_required/);
  assert.equal(sql.prepare('SELECT count(*) n FROM control_jobs').get().n,0);
  const good=await rawControlTool(owner,'execute_server_command',{...args,approval_description:testDescription});
  assert.equal(good.status,'awaiting_approval');
  const row=(await approval.approvalView(owner)).jobs[0];assert.equal(row.approval_description,testDescription);assert.equal(row.description_valid,true);
  const read=await rawControlTool(owner,'execute_server_command',{access_token,request_key:'cn_read_still_direct',command:'id'});assert.equal(read.status,'pending');
});
test('legacy missing descriptions cannot be approved even as exceptions; rejection remains available',async()=>{
  const access_token=(await accept()).access_token;
  const j=await controlTool(owner,'execute_server_command',{access_token,request_key:'cn_legacy_missing_01',command:'printf test'});
  sql.prepare('UPDATE control_jobs SET approval_description=NULL WHERE job_id=?').run(j.job_id);
  assert.equal((await approval.approvalView(owner)).jobs[0].description_valid,false);
  await assert.rejects(()=>approveJob(j.job_id,'approve',{override_checks:'yes'}),/approval_description_required/);
  await approveJob(j.job_id,'reject');
  assert.equal(sql.prepare('SELECT status FROM control_jobs WHERE job_id=?').get(j.job_id).status,'rejected');
});
test('approval signatures bind the Chinese explanation and request-key retries cannot change it',async()=>{
  const access_token=(await accept()).access_token;
  const args={access_token,request_key:'cn_bound_description',command:'printf test',approval_description:testDescription};
  const j=await rawControlTool(owner,'execute_server_command',args);
  await assert.rejects(()=>rawControlTool(owner,'execute_server_command',{...args,approval_description:'内容：执行另一项虚构操作；目的：检查说明不可被替换；影响：仍然仅操作测试数据，不修改真实服务器。'}),/request_key_conflict/);
  const item=(await approval.approvalView(owner)).jobs[0];
  sql.prepare('UPDATE control_jobs SET approval_description=? WHERE job_id=?').run(testDescription+'补充：这是另一份说明。',j.job_id);
  const req=new Request('https://mio-core-control.xuren-qib.chatgpt.site/api/approvals',{method:'POST',headers:{...Object.fromEntries(owner.headers),origin:'https://mio-core-control.xuren-qib.chatgpt.site','sec-fetch-site':'same-origin'},body:new URLSearchParams({job_id:j.job_id,decision:'approve',csrf:item.csrf,csrf_expires:String(item.csrf_expires)})});
  await assert.rejects(()=>approval.decideApproval(req),/invalid_approval/);
});
async function temporaryRequest(extra={},request=owner,view=null){
  const v=view??await approval.approvalView(request),f=v.temporary_form;
  return new Request('https://mio-core-control.xuren-qib.chatgpt.site/api/temporary-authorization',{method:'POST',headers:{...Object.fromEntries(request.headers),origin:'https://mio-core-control.xuren-qib.chatgpt.site','sec-fetch-site':'same-origin'},body:new URLSearchParams({decision:'enable',minutes:'30',confirm_all:'yes',version:f.version,csrf:f.csrf,csrf_expires:String(f.csrf_expires),...extra})});
}
test('temporary window: default off; owner, duration, confirmation and CSRF required; replay denied',async()=>{
  assert.equal((await approval.approvalView(owner)).temporary,null);
  for(const minutes of ['0','1441','1.5','NaN'])await assert.rejects(()=>temporaryRequest({minutes}).then(approval.decideTemporary),/invalid_temporary_duration/);
  await assert.rejects(()=>temporaryRequest({confirm_all:'no'}).then(approval.decideTemporary),/invalid_temporary_duration/);
  await assert.rejects(()=>temporaryRequest({csrf:'x'}).then(approval.decideTemporary),/invalid_approval/);
  const evil=await temporaryRequest();evil.headers.set('origin','https://evil.test');await assert.rejects(()=>approval.decideTemporary(evil),/approval_origin_denied/);
  const anonymous=await temporaryRequest();anonymous.headers.delete('oai-authenticated-user-email');await assert.rejects(()=>approval.decideTemporary(anonymous),/owner_required/);
  const old=await approval.approvalView(owner);
  await approval.decideTemporary(await temporaryRequest({},owner,old));
  assert.ok((await approval.approvalView(owner)).temporary);
  await assert.rejects(()=>temporaryRequest({},owner,old).then(approval.decideTemporary),/approval_already_used/);
  await approval.decideTemporary(await temporaryRequest({decision:'disable'}));
  assert.equal((await approval.approvalView(owner)).temporary,null);
  await assert.rejects(()=>temporaryRequest({},owner,old).then(approval.decideTemporary),/approval_already_used/);
});
test('temporary all scope queues root without individual approval, keeps Chinese and rules checks, preserves waiting jobs',async()=>{
  const access_token=(await accept()).access_token;
  const waiting=await controlTool(owner,'execute_server_command',{access_token,request_key:'temp_waiting_0001',command:'printf old'});
  await approval.decideTemporary(await temporaryRequest());
  await assert.rejects(()=>rawControlTool(owner,'execute_server_command',{access_token,request_key:'temp_missing_0001',command:'printf no'}),/approval_description_required/);
  await assert.rejects(()=>controlTool(owner,'execute_server_command',{access_token:'0'.repeat(64),request_key:'temp_norules_0001',command:'printf no'}),/rules_acceptance_required/);
  const j=await controlTool(owner,'execute_server_command',{access_token,request_key:'temp_root_000001',command:'printf synthetic',as_root:true});
  assert.equal(j.status,'pending');assert.equal(j.authorization,'temporary');
  assert.equal(sql.prepare('SELECT status FROM control_jobs WHERE job_id=?').get(waiting.job_id).status,'awaiting_approval');
  const lease=(await (await callMachine('poll')).json()).job;assert.equal(lease.job_id,j.job_id);assert.equal(lease.payload.as_root,true);
  assert.equal(Object.keys(lease).length,8); // original agent frame unchanged
  assert.ok(sql.prepare("SELECT 1 FROM control_audit WHERE event='temporary_authorization_used'").get());
});
test('temporary expiry, revocation and policy changes block dispatch; new jobs return to owner approval',async()=>{
  for(const mode of ['expire','close','policy']){
    sql.exec('DELETE FROM temporary_grants; DELETE FROM control_jobs;');
    const access_token=(await accept()).access_token;
    await approval.decideTemporary(await temporaryRequest());
    const j=await controlTool(owner,'execute_server_command',{access_token,request_key:'temp_revoke_'+mode,command:'printf synthetic'});
    if(mode==='expire')sql.exec('UPDATE temporary_grants SET expires_at=0');
    if(mode==='policy')sql.exec("UPDATE temporary_grants SET policy_sha256='old'");
    if(mode==='close')await approval.decideTemporary(await temporaryRequest({decision:'disable'}));
    assert.equal((await (await callMachine('poll')).json()).job,null);
    assert.equal(sql.prepare('SELECT status FROM control_jobs WHERE job_id=?').get(j.job_id).status,'rejected');
    assert.equal((await controlTool(owner,'execute_server_command',{access_token,request_key:'temp_after_'+mode,command:'printf new'})).status,'awaiting_approval');
  }
});
test('temporary owner exception bypasses holds without clearing failed checks; individually approved jobs survive closing',async()=>{
  const access_token=(await accept()).access_token;
  const manual=await controlTool(owner,'execute_server_command',{access_token,request_key:'temp_manual_0001',command:'printf manual'});await approveJob(manual.job_id);
  sql.prepare('INSERT INTO behavior_state VALUES(?,?,?,?,0,0,1)').run(await sha('owner-site-id'),1,'a','b');
  await approval.decideTemporary(await temporaryRequest());
  const j=await controlTool(owner,'execute_server_command',{access_token,request_key:'temp_exception_001',command:'printf synthetic'});
  assert.equal((await (await callMachine('poll')).json()).job.job_id,j.job_id);
  assert.equal(sql.prepare('SELECT paused FROM behavior_state').get().paused,1);
  await approval.decideTemporary(await temporaryRequest({decision:'disable'}));
  sql.exec('DELETE FROM behavior_state;');
  assert.equal((await (await callMachine('poll')).json()).job.job_id,manual.job_id);
});
