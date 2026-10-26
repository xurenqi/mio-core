import {env} from 'cloudflare:workers';
import {actor} from './control-server';
import {json,readBody} from './mio-server';
import {canonical,sha,sign,verify,uuid,hex,exact} from './control-protocol.mjs';
import {sameOriginApproval,validApprovalDescription,SITE_ORIGIN} from './behavior.mjs';
import {SERVER_ID,tencentArgs,READ_COMMANDS} from './tencent-protocol.mjs';
import {fetchTencentStatus} from './tencent-status-client.mjs';
import {tencentJobRequest} from './tencent-job-client.mjs';
const now=()=>Math.floor(Date.now()/1000);
function db(){if(!env.DB)throw Error('storage_unavailable');return env.DB;}
function secret(){const s=(env as any).TENCENT_CONTROL_SECRET;if(!s)throw Error('tencent_not_configured');return s;}
const reverse=()=>['reverse-status','reverse-control'].includes(env.TENCENT_CONNECTION_MODE??'');
export async function tencentPolicyHash(){return sha(canonical({revision:env.TENCENT_POLICY_REVISION??'tencent-control-20261026-v3',server:SERVER_ID,read_commands:[...READ_COMMANDS].sort(),max_command_seconds:90,max_grant_minutes:1440,rules:'Only the human owner enables or revokes temporary authorization. New authorized plugin operations including explicit root can skip per-job approval during the window. Existing requests are not approved. Unleased jobs expire on close, expiry or rule change. Claimed jobs can finish. SSH and deployment are outside this gate.'}));}
async function expireTemporaryJobs(){
 await db().prepare("UPDATE tencent_jobs SET status='expired' WHERE status IN ('pending','authorizing') AND EXISTS (SELECT 1 FROM tencent_job_grants m WHERE m.job_id=tencent_jobs.job_id) AND NOT EXISTS (SELECT 1 FROM tencent_job_grants m JOIN tencent_temporary_grants g ON g.grant_id=m.grant_id AND g.actor_hash=tencent_jobs.actor_hash WHERE m.job_id=tencent_jobs.job_id AND m.policy_sha256=? AND g.policy_sha256=? AND g.expires_at>?)").bind(await tencentPolicyHash(),await tencentPolicyHash(),now()).run();
}
async function activeTemporary(owner:string){return db().prepare('SELECT grant_id,issued_at,expires_at FROM tencent_temporary_grants WHERE actor_hash=? AND policy_sha256=? AND expires_at>?').bind(owner,await tencentPolicyHash(),now()).first<any>();}
async function temporaryAudit(owner:string,id:string,event:string){
 await db().prepare('INSERT INTO tencent_temporary_audit(event_id,actor_hash,grant_id,event,at) VALUES(?,?,?,?,?)').bind(crypto.randomUUID(),owner,id,event,now()).run();
 await db().prepare('DELETE FROM tencent_temporary_audit WHERE event_id NOT IN (SELECT event_id FROM tencent_temporary_audit ORDER BY at DESC,event_id DESC LIMIT 1000)').run();
}
async function dispatchReverse(owner:string,id:string){
 if(env.TENCENT_CONNECTION_MODE!=='reverse-control')return;
 await expireTemporaryJobs();
 const policy=await tencentPolicyHash();
 const row=await db().prepare("UPDATE tencent_jobs SET status='leased' WHERE job_id=? AND actor_hash=? AND status='pending' AND expires_at>? AND (NOT EXISTS (SELECT 1 FROM tencent_job_grants m WHERE m.job_id=tencent_jobs.job_id) OR EXISTS (SELECT 1 FROM tencent_job_grants m JOIN tencent_temporary_grants g ON g.grant_id=m.grant_id AND g.actor_hash=tencent_jobs.actor_hash WHERE m.job_id=tencent_jobs.job_id AND m.policy_sha256=? AND g.policy_sha256=? AND g.expires_at>?)) RETURNING payload_json,payload_sha256,expires_at").bind(id,owner,now(),policy,policy,now()).first<any>();
 if(!row)return;
 const payload=JSON.parse(row.payload_json);
 try{await tencentJobRequest(secret(),'POST','/jobs',{job_id:id,payload,payload_sha256:row.payload_sha256,approved:payload.as_root||!READ_COMMANDS.has(payload.command),expires_at:Math.min(row.expires_at,now()+120)});}
 catch{await db().prepare("UPDATE tencent_jobs SET status='uncertain' WHERE job_id=? AND actor_hash=? AND status='leased'").bind(id,owner).run();}
}
async function refreshReverseResult(owner:string,id:string){
 const row=await db().prepare('SELECT status,payload_sha256 FROM tencent_jobs WHERE job_id=? AND actor_hash=?').bind(id,owner).first<any>();
 if(!row||!['leased','uncertain'].includes(row.status))return;
 try{
  const data=await tencentJobRequest(secret(),'GET','/jobs/'+id,null);
  if(data.payload_sha256!==row.payload_sha256)return;
  if(data.result)await db().prepare("UPDATE tencent_jobs SET status=?,result_json=? WHERE job_id=? AND actor_hash=? AND status IN ('leased','uncertain')").bind(data.status,JSON.stringify(data.result),id,owner).run();
 }catch{}
}
async function ready(){
 await db().prepare(`CREATE TABLE IF NOT EXISTS tencent_jobs (job_id TEXT PRIMARY KEY, actor_hash TEXT NOT NULL, request_key TEXT NOT NULL, payload_json TEXT NOT NULL, payload_sha256 TEXT NOT NULL, description TEXT, status TEXT NOT NULL, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, lease_token TEXT, result_json TEXT, UNIQUE(actor_hash,request_key))`).run();
 await db().prepare(`CREATE TABLE IF NOT EXISTS tencent_snapshot (id TEXT PRIMARY KEY, snapshot_json TEXT NOT NULL, received_at INTEGER NOT NULL)`).run();
 await db().prepare(`CREATE TABLE IF NOT EXISTS tencent_temporary_grants (actor_hash TEXT PRIMARY KEY,grant_id TEXT NOT NULL,policy_sha256 TEXT NOT NULL,issued_at INTEGER NOT NULL,expires_at INTEGER NOT NULL)`).run();
 await db().prepare(`CREATE TABLE IF NOT EXISTS tencent_job_grants (job_id TEXT PRIMARY KEY,grant_id TEXT NOT NULL,policy_sha256 TEXT NOT NULL)`).run();
 await db().prepare(`CREATE TABLE IF NOT EXISTS tencent_temporary_audit (event_id TEXT PRIMARY KEY,actor_hash TEXT NOT NULL,grant_id TEXT NOT NULL,event TEXT NOT NULL,at INTEGER NOT NULL)`).run();
 await expireTemporaryJobs();
}
export async function tencentTool(request:Request,name:string,args:any){
 const owner=await actor(request),a=tencentArgs(name,args);await ready();
 if(name==='get_tencent_server_status'){
  let connection_error:string|null=null;
  if(reverse()){
   try{
    const snapshot=await fetchTencentStatus(secret());
    await db().prepare('INSERT INTO tencent_snapshot(id,snapshot_json,received_at) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET snapshot_json=excluded.snapshot_json,received_at=excluded.received_at').bind(SERVER_ID,JSON.stringify(snapshot),snapshot.collected_at).run();
   }catch(e){const code=e instanceof Error?e.message:'';connection_error=/^upstream_[a-z0-9_]+$/.test(code)?code:'connection_unavailable';}
  }
  const row=await db().prepare('SELECT snapshot_json,received_at FROM tencent_snapshot WHERE id=?').bind(SERVER_ID).first<any>();
  const temporary=await activeTemporary(owner);
  return {server_id:SERVER_ID,address:'43.142.144.10',temporary_authorization:{enabled:Boolean(temporary),expires_at:temporary?.expires_at??null},connection_mode:env.TENCENT_CONNECTION_MODE??'outbound-agent',connection_error,...(row?{snapshot:JSON.parse(row.snapshot_json),received_at:row.received_at,age_seconds:now()-row.received_at,stale:Boolean(connection_error)||now()-row.received_at>90}:{stale:true,status:'not_connected'})};
 }
 if(name==='get_tencent_server_job_result'){
  if(env.TENCENT_CONNECTION_MODE==='reverse-control')await refreshReverseResult(owner,a.job_id);
  const row=await db().prepare('SELECT job_id,status,result_json,expires_at FROM tencent_jobs WHERE job_id=? AND actor_hash=?').bind(a.job_id,owner).first<any>();
  if(!row)throw Error('job_not_found');return {server_id:SERVER_ID,job_id:row.job_id,status:row.status==='leased'&&now()>row.expires_at?'uncertain':['pending','awaiting_approval'].includes(row.status)&&now()>row.expires_at?'expired':row.status,result:row.result_json?JSON.parse(row.result_json):null};
 }
 if(env.TENCENT_CONNECTION_MODE==='reverse-status')return {server_id:SERVER_ID,status:'unavailable',message:'当前仅接入控制中心主动查询的只读状态接口，命令管理尚未接通。'};
 secret();
 if(a.needsApproval&&!validApprovalDescription(a.description))throw Error('approval_description_required');
 const payload=canonical(a.payload),hash=await sha(payload);
 const frame=(row:any)=>({server_id:SERVER_ID,job_id:row.job_id,status:row.status,...(row.status==='awaiting_approval'?{approval_url:SITE_ORIGIN+'/tencent',message:'等待所有者本人批准，AI 不得代点。'}:{message:row.status==='uncertain'?'提交结果不确定，请查询原任务，不得自动重复执行。':'已提交，须查询实际结果。'})});
 let row=await db().prepare('SELECT * FROM tencent_jobs WHERE actor_hash=? AND request_key=?').bind(owner,a.request_key).first<any>();
 if(row){if(row.payload_sha256!==hash||row.description!==a.description)throw Error('request_key_conflict');return frame(row);}
 await db().prepare("DELETE FROM tencent_jobs WHERE created_at<? AND status NOT IN ('pending','leased','awaiting_approval')").bind(now()-7*86400).run();
 await db().prepare('DELETE FROM tencent_job_grants WHERE NOT EXISTS (SELECT 1 FROM tencent_jobs j WHERE j.job_id=tencent_job_grants.job_id)').run();
 const temporary=a.needsApproval&&env.TENCENT_CONNECTION_MODE==='reverse-control'?await activeTemporary(owner):null;
 const newId=crypto.randomUUID(),created=now();
 await db().prepare("INSERT OR IGNORE INTO tencent_jobs (job_id,actor_hash,request_key,payload_json,payload_sha256,description,status,created_at,expires_at) SELECT ?,?,?,?,?,?,?,?,? WHERE (SELECT count(*) FROM tencent_jobs WHERE actor_hash=? AND status IN ('pending','authorizing','leased','awaiting_approval') AND expires_at>?)<10").bind(newId,owner,a.request_key,payload,hash,a.description,temporary?'authorizing':a.needsApproval?'awaiting_approval':'pending',created,temporary?Math.min(created+180,temporary.expires_at):created+(a.needsApproval?900:180),owner,created).run();
 row=await db().prepare('SELECT * FROM tencent_jobs WHERE actor_hash=? AND request_key=?').bind(owner,a.request_key).first<any>();
 if(!row)throw Error('queue_full');if(row.payload_sha256!==hash||row.description!==a.description)throw Error('request_key_conflict');
 if(temporary&&row.job_id===newId){
  const policy=await tencentPolicyHash();
  await db().prepare('INSERT INTO tencent_job_grants(job_id,grant_id,policy_sha256) VALUES(?,?,?)').bind(newId,temporary.grant_id,policy).run();
  await db().prepare("UPDATE tencent_jobs SET status='pending' WHERE job_id=? AND status='authorizing'").bind(newId).run();
  await expireTemporaryJobs();await temporaryAudit(owner,temporary.grant_id,'temporary_operation_queued');
 }
 await dispatchReverse(owner,row.job_id);
 row=await db().prepare('SELECT * FROM tencent_jobs WHERE job_id=? AND actor_hash=?').bind(row.job_id,owner).first<any>();return frame(row);
}
export async function tencentMachine(request:Request){
 if(reverse())return json({error:'outbound_agent_disabled'},410);
 let raw;try{raw=await readBody(request,100000);}catch{return json({error:'invalid_body'},400);}
 const ts=request.headers.get('x-tencent-timestamp')||'';
 try{
  if(!/^\d{10}$/.test(ts)||Math.abs(now()-Number(ts))>90||!await verify(secret(),'tencent-request-v1\n'+ts+'\n'+raw,request.headers.get('x-tencent-signature')))return json({error:'unauthorized'},401);
  const b=JSON.parse(raw);exact(b,['server_id','nonce','snapshot','ack']);
  if(b.server_id!==SERVER_ID||!uuid.test(b.nonce))throw Error('bad_request');
  exact(b.snapshot,['collected_at','uptime_seconds','memory_total_bytes','memory_available_bytes','disk_total_bytes','disk_free_bytes','services']);
  if(!Number.isInteger(b.snapshot.collected_at)||Math.abs(now()-b.snapshot.collected_at)>90)throw Error('bad_snapshot');
  for(const k of ['uptime_seconds','memory_total_bytes','memory_available_bytes','disk_total_bytes','disk_free_bytes'])if(!Number.isFinite(b.snapshot[k])||b.snapshot[k]<0)throw Error('bad_snapshot');
  exact(b.snapshot.services,['memory-core','cloudflared','tencent-chatgpt-agent']);
  if(Object.values(b.snapshot.services).some(v=>!['active','inactive','failed','unknown'].includes(String(v))))throw Error('bad_snapshot');
  await ready();
  await db().prepare('INSERT INTO tencent_snapshot(id,snapshot_json,received_at) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET snapshot_json=excluded.snapshot_json,received_at=excluded.received_at WHERE excluded.received_at>tencent_snapshot.received_at').bind(SERVER_ID,JSON.stringify(b.snapshot),b.snapshot.collected_at).run();
  let accepted=false;
  if(b.ack!==null){
   exact(b.ack,['job_id','lease_token','result']);const r=b.ack.result;
   exact(r,['status','exit_code','stdout','stderr','truncated','started_at','finished_at']);
   if(!uuid.test(b.ack.job_id)||!hex.test(b.ack.lease_token)||!['succeeded','failed','timed_out','uncertain','rejected'].includes(r.status)||!(r.exit_code===null||Number.isInteger(r.exit_code))||typeof r.stdout!=='string'||typeof r.stderr!=='string'||new TextEncoder().encode(r.stdout+r.stderr).length>32768||typeof r.truncated!=='boolean'||!Number.isInteger(r.started_at)||!Number.isInteger(r.finished_at)||r.finished_at<r.started_at)throw Error('bad_ack');
   const res=JSON.stringify(r);
   await db().prepare("UPDATE tencent_jobs SET status=?,result_json=? WHERE job_id=? AND lease_token=? AND status='leased'").bind(r.status,res,b.ack.job_id,b.ack.lease_token).run();
   const row=await db().prepare('SELECT result_json FROM tencent_jobs WHERE job_id=? AND lease_token=?').bind(b.ack.job_id,b.ack.lease_token).first<any>();accepted=row?.result_json===res;
   if(!accepted)throw Error('ack_not_accepted');
  }
  await db().prepare("UPDATE tencent_jobs SET status='expired' WHERE status IN ('pending','awaiting_approval') AND expires_at<?").bind(now()).run();
  const lease=await sha(crypto.randomUUID()+crypto.randomUUID());
  const job=await db().prepare("UPDATE tencent_jobs SET status='leased',lease_token=?,expires_at=? WHERE job_id=(SELECT job_id FROM tencent_jobs WHERE status='pending' AND expires_at>=? ORDER BY created_at,job_id LIMIT 1) AND status='pending' RETURNING job_id,payload_json,payload_sha256,lease_token").bind(lease,now()+180,now()).first<any>();
  const body=JSON.stringify({server_id:SERVER_ID,nonce:b.nonce,accepted,job:job?{job_id:job.job_id,payload:JSON.parse(job.payload_json),payload_sha256:job.payload_sha256,lease_token:job.lease_token}:null});
  return new Response(body,{headers:{'Content-Type':'application/json','Cache-Control':'no-store','x-tencent-signature':await sign(secret(),'tencent-response-v1\n'+b.nonce+'\n'+body)}});
 }catch{return json({error:'invalid_agent_request'},400);}
}
export async function tencentApprovalView(request:Request){
 const owner=await actor(request);await ready();
 const rows=await db().prepare("SELECT job_id,payload_json,payload_sha256,description,created_at,expires_at FROM tencent_jobs WHERE actor_hash=? AND status='awaiting_approval' AND expires_at>? ORDER BY created_at LIMIT 10").bind(owner,now()).all<any>();
 const exp=now()+600;
 return Promise.all(rows.results.map(async r=>({...r,payload:JSON.parse(r.payload_json),csrf_expires:exp,csrf:await sign(secret(),'tencent-approve-v1\n'+owner+'\n'+r.job_id+'\n'+r.payload_sha256+'\n'+await sha(r.description)+'\n'+exp)})));
}
export async function tencentDecide(request:Request){
 if(!sameOriginApproval(request)||!request.headers.get('content-type')?.startsWith('application/x-www-form-urlencoded'))throw Error('approval_denied');
 const owner=await actor(request),f=new URLSearchParams(await readBody(request,8192));await ready();
 const id=f.get('job_id'),decision=f.get('decision'),exp=Number(f.get('csrf_expires'));
 if(!uuid.test(id||'')||!['approve','reject'].includes(decision||'')||!Number.isInteger(exp)||exp<now()||exp>now()+610)throw Error('approval_denied');
 const row=await db().prepare("SELECT payload_sha256,description FROM tencent_jobs WHERE job_id=? AND actor_hash=? AND status='awaiting_approval' AND expires_at>?").bind(id,owner,now()).first<any>();
 if(!row||!validApprovalDescription(row.description)||!await verify(secret(),'tencent-approve-v1\n'+owner+'\n'+id+'\n'+row.payload_sha256+'\n'+await sha(row.description)+'\n'+exp,f.get('csrf')))throw Error('approval_denied');
 const updated=await db().prepare("UPDATE tencent_jobs SET status=?,expires_at=? WHERE job_id=? AND actor_hash=? AND status='awaiting_approval' AND expires_at>?").bind(decision==='approve'?'pending':'rejected',now()+180,id,owner,now()).run();
 if(updated.meta.changes!==1)throw Error('approval_already_used');
 if(decision==='approve')await dispatchReverse(owner,id!);
}
export async function tencentRecent(request:Request){
 const owner=await actor(request);await ready();
 const rows=await db().prepare('SELECT job_id,status,payload_json,created_at FROM tencent_jobs WHERE actor_hash=? ORDER BY created_at DESC,rowid DESC LIMIT 10').bind(owner).all<any>();
 return Promise.all(rows.results.map(async r=>({...r,payload:JSON.parse(r.payload_json),...await tencentTool(request,'get_tencent_server_job_result',{job_id:r.job_id})})));
}
export async function tencentTemporaryView(request:Request){
 const owner=await actor(request);await ready();
 const policy=await tencentPolicyHash(),temporary=await activeTemporary(owner);
 const record=await db().prepare('SELECT grant_id FROM tencent_temporary_grants WHERE actor_hash=?').bind(owner).first<any>();
 const version=record?.grant_id??'off',exp=now()+600;
 return {temporary,version,csrf_expires:exp,csrf:await sign(secret(),'tencent-temporary-v1\n'+owner+'\n'+policy+'\n'+version+'\n'+exp)};
}
// Human browser form only. Not exposed through MCP.
export async function tencentDecideTemporary(request:Request){
 if(!sameOriginApproval(request)||!request.headers.get('content-type')?.startsWith('application/x-www-form-urlencoded'))throw Error('approval_denied');
 const owner=await actor(request);await ready();
 if(env.TENCENT_CONNECTION_MODE!=='reverse-control')throw Error('connection_not_ready');
 const f=new URLSearchParams(await readBody(request,8192)),version=f.get('version'),decision=f.get('decision'),exp=Number(f.get('csrf_expires')),policy=await tencentPolicyHash();
 if(!version||(version!=='off'&&!uuid.test(version))||!['enable','disable'].includes(decision??'')||!Number.isSafeInteger(exp)||exp<now()||exp>now()+610||!await verify(secret(),'tencent-temporary-v1\n'+owner+'\n'+policy+'\n'+version+'\n'+exp,f.get('csrf')))throw Error('approval_denied');
 const current=await db().prepare('SELECT * FROM tencent_temporary_grants WHERE actor_hash=?').bind(owner).first<any>();
 if((current?.grant_id??'off')!==version)throw Error('approval_already_used');
 if(decision==='disable'){
  const r=await db().prepare('UPDATE tencent_temporary_grants SET grant_id=?,expires_at=0 WHERE actor_hash=? AND grant_id=?').bind(crypto.randomUUID(),owner,version).run();
  if(r.meta.changes!==1)throw Error('approval_already_used');
  await expireTemporaryJobs();await temporaryAudit(owner,version,'temporary_closed');return;
 }
 const minutes=Number(f.get('minutes'));
 if(!Number.isSafeInteger(minutes)||minutes<1||minutes>1440||f.get('confirm_all')!=='yes')throw Error('invalid_temporary_duration');
 if(current&&current.expires_at>now()&&current.policy_sha256===policy)throw Error('approval_already_used');
 const id=crypto.randomUUID(),created=now();
 const saved=await db().prepare('INSERT INTO tencent_temporary_grants(actor_hash,grant_id,policy_sha256,issued_at,expires_at) VALUES(?,?,?,?,?) ON CONFLICT(actor_hash) DO UPDATE SET grant_id=excluded.grant_id,policy_sha256=excluded.policy_sha256,issued_at=excluded.issued_at,expires_at=excluded.expires_at WHERE tencent_temporary_grants.grant_id=?').bind(owner,id,policy,created,created+minutes*60,version).run();
 if(saved.meta.changes!==1)throw Error('approval_already_used');
 await temporaryAudit(owner,id,'temporary_opened');
}
