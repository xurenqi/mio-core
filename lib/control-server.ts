import {env,waitUntil} from 'cloudflare:workers';
import {tickIdleCognition,idleClockRequest} from './idle-cognition-runner.mjs';
import {canonical,sha,sign,verify,exact,uuid,hex,validateResult,normalize} from './control-protocol.mjs';
import {json,readBody} from './mio-server';
import {SERVER_GUIDE} from './server-guide.generated.mjs';
import {validateRulesArguments} from './rules-protocol.mjs';
import {requiresApproval,docRepair,SITE_ORIGIN,validApprovalDescription} from './behavior.mjs';
import {inspectReceipt,audit,pauseUnverified} from './approval-server';
function db() {if(!env.DB)throw Error('storage_unavailable');return env.DB;}
const now=()=>Math.floor(Date.now()/1000);
export async function actor(request:Request) {
  const id=request.headers.get('oai-authenticated-user-id');
  const email=request.headers.get('oai-authenticated-user-email');
  if(!id||!email||!env.MIO_CONTROL_OWNER_EMAIL||email.toLowerCase()!==env.MIO_CONTROL_OWNER_EMAIL.toLowerCase())throw Error('owner_required');
  return sha(id);
}
async function freshToken(){return sha(crypto.randomUUID()+crypto.randomUUID());}
export async function rulesTool(request:Request,name:string,args:any){
  const owner=await actor(request);validateRulesArguments(name,args);
  if(name==='get_server_rules'){
    const token=await freshToken();const created=now();
    await db().prepare('DELETE FROM rules_sessions WHERE expires_at < ?').bind(created-7*86400).run();
    await db().prepare('INSERT INTO rules_sessions (reading_hash,actor_hash,policy_sha256,issued_at,expires_at) VALUES (?,?,?,?,?)').bind(await sha(token),owner,SERVER_GUIDE.policy_sha256,created,created+1800).run();
    return {...SERVER_GUIDE,reading_token:token,reading_expires_at:created+1800,acceptance_required:true,agreement:'我已阅读并同意遵守当前规则',next_tool:'accept_server_rules'};
  }
  if(args.policy_version!==SERVER_GUIDE.policy_version)throw Error('rules_version_changed');
  const token=await freshToken(),created=now();
  const accepted=await db().prepare('UPDATE rules_sessions SET accepted_at=?,grant_hash=?,expires_at=? WHERE reading_hash=? AND actor_hash=? AND policy_sha256=? AND accepted_at IS NULL AND expires_at>? RETURNING accepted_at').bind(created,await sha(token),created+3600,await sha(args.reading_token),owner,SERVER_GUIDE.policy_sha256,created).first<any>();
  if(!accepted)throw Error('rules_reading_expired_or_consumed');
  return {status:'accepted',policy_version:SERVER_GUIDE.policy_version,access_token:token,expires_at:created+3600,message:'仅供本次会话使用，命令/文件/结果接口需携带 access_token，不要分享或复述令牌。'};
}
async function requireGrant(owner:string,token:string){
  if(!hex.test(token||''))throw Error('rules_acceptance_required');
  const hash=await sha(token);
  const row=await db().prepare('SELECT policy_sha256,expires_at FROM rules_sessions WHERE actor_hash=? AND grant_hash=? AND accepted_at IS NOT NULL').bind(owner,hash).first<any>();
  if(!row||row.expires_at<=now())throw Error('rules_acceptance_required');
  if(row.policy_sha256!==SERVER_GUIDE.policy_sha256)throw Error('rules_version_changed');
  return hash;
}
export async function controlTool(request:Request,name:string,args:unknown) {
  const owner=await actor(request);const normalized=normalize(name,args);
  const grant=await requireGrant(owner,normalized.access_token);
  if(name==='get_server_job_result') {
    const row=await db().prepare('SELECT job_id,status,result_json,created_at,expires_at,check_status FROM control_jobs WHERE job_id=? AND actor_hash=?').bind(normalized.job_id,owner).first<any>();
    if(!row)throw Error('job_not_found');
    const behavior=await db().prepare('SELECT paused,context_verified,changelog_verified FROM behavior_state WHERE actor_hash=?').bind(owner).first<any>();
    return {...row,status:['pending','awaiting_approval'].includes(row.status)&&row.expires_at<now()?'expired':row.status==='leased'&&row.expires_at+150<now()?'uncertain':row.status,result:row.result_json?JSON.parse(row.result_json):null,result_json:undefined,
      behavior:behavior?{paused:Boolean(behavior.paused),documentation_required:!behavior.context_verified||!behavior.changelog_verified}:null,
      ...(row.status==='awaiting_approval'?{approval_url:SITE_ORIGIN+'/approvals',message:'等待所有者在控制中心核对并批准；AI 不得自行批准。'}:{}),
      ...(row.status==='rejected'&&!row.result_json?{message:'任务被所有者或规则门禁拒绝，未交给执行器。请核查审批与规则状态。'}:{})};
  }
  const {operation,payload,request_key}=normalized;
  if(!env.MIO_CONTROL_SECRET)throw Error('control_not_configured');
  const payload_json=canonical(payload), hash=await sha(canonical({operation,payload}));
  const needsApproval=requiresApproval(operation,payload),repair=docRepair(operation,payload);
  const description=normalized.approval_description??null;
  if(needsApproval&&!validApprovalDescription(description))throw Error('approval_description_required');
  if(description!==null&&(typeof description!=='string'||new TextEncoder().encode(description).length>2048))throw Error('approval_description_required');
  let row=await db().prepare('SELECT job_id,payload_sha256,status,approval_description,temporary_grant_id FROM control_jobs WHERE actor_hash=? AND request_key=?').bind(owner,request_key).first<any>();
  const frame=(row:any)=>({...row,authorization:row.temporary_grant_id?'temporary':row.status==='awaiting_approval'?'owner_required':'standard',...(row.status==='awaiting_approval'?{approval_url:SITE_ORIGIN+'/approvals',message:'等待所有者在控制中心核对并批准；不要自行操作审批按钮。'}:{message:'任务已排队；请查询真实结果。'})});
  if(row){if(row.payload_sha256!==hash||row.approval_description!==description)throw Error('request_key_conflict');return frame(row);}
  await db().prepare("UPDATE control_jobs SET status='uncertain',finished_at=? WHERE status='leased' AND expires_at<?").bind(now(),now()-150).run();
  await db().prepare("DELETE FROM control_jobs WHERE status NOT IN ('pending','leased') AND finished_at < ?").bind(now()-86400).run();
  const id=crypto.randomUUID(),created=now();
  const temporary=needsApproval?await db().prepare('SELECT grant_id,issued_at,expires_at FROM temporary_grants WHERE actor_hash=? AND policy_sha256=? AND expires_at>?').bind(owner,SERVER_GUIDE.policy_sha256,created).first<any>():null;
  await db().prepare("INSERT OR IGNORE INTO control_jobs (job_id,actor_hash,request_key,operation,payload_json,payload_sha256,status,created_at,expires_at,rules_grant_hash,requires_approval,is_doc_repair,requested_at,approval_description,temporary_grant_id,owner_approved_at,approval_override) SELECT ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,? WHERE (SELECT count(*) FROM control_jobs WHERE actor_hash=? AND status IN ('pending','leased','awaiting_approval') AND expires_at>?) < 10").bind(id,owner,request_key,operation,payload_json,hash,needsApproval&&!temporary?'awaiting_approval':'pending',created,temporary?Math.min(created+180,temporary.expires_at):created+(needsApproval?900:180),grant,needsApproval?1:0,repair?1:0,created,description,temporary?.grant_id??null,temporary?.issued_at??null,temporary?1:0,owner,created).run();
  row=await db().prepare('SELECT job_id,payload_sha256,status,approval_description,temporary_grant_id FROM control_jobs WHERE actor_hash=? AND request_key=?').bind(owner,request_key).first<any>();
  if(!row)throw Error('queue_full');if(row.payload_sha256!==hash||row.approval_description!==description)throw Error('request_key_conflict');
  await audit(owner,row.job_id,temporary?'temporary_authorization_used':needsApproval?'approval_requested':'read_check_queued');
  return frame(row);
}
export async function machine(request:Request,kind:'poll'|'ack') {
  const pathname='/api/control/'+kind;
  let raw:string;
  try{raw=await readBody(request,524288);}catch{return json({error:'invalid_body'},400);}
  if(kind==='poll'&&request.headers.has('x-mio-yuexi-clock')) {
    const secret=(env as typeof env & {MIO_YUEXI_SECRET?:string}).MIO_YUEXI_SECRET;
    const accepted=await idleClockRequest(secret,raw,request.headers.get('x-mio-yuexi-clock'));
    if(!accepted||!secret)return json({error:'unauthorized'},401);
    waitUntil(tickIdleCognition(db(),secret));
    return new Response(accepted.reply,{headers:{'content-type':'application/json','cache-control':'no-store',
      'x-mio-yuexi-clock-reply':accepted.signature}});
  }
  const timestamp=request.headers.get('x-mio-control-timestamp')||'';
  if(!/^\d{10}$/.test(timestamp)||Math.abs(now()-Number(timestamp))>90||!await verify(env.MIO_CONTROL_SECRET,'mio-control-request-v1\n'+timestamp+'\nPOST\n'+pathname+'\n'+raw,request.headers.get('x-mio-control-signature')))return json({error:'unauthorized'},401);
  try {
    const b=JSON.parse(raw);exact(b,kind==='poll'?['schema_version','server_id','nonce']:['schema_version','server_id','nonce','job_id','lease_token','payload_sha256','result']);
    if(b.schema_version!==1||b.server_id!=='singapore-cloud'||!uuid.test(b.nonce))throw Error('invalid_request');
    let response:object;
    if(kind==='ack') {
      if(!uuid.test(b.job_id)||!hex.test(b.lease_token)||!hex.test(b.payload_sha256))throw Error('invalid_ack');validateResult(b.result);
      const result_json=JSON.stringify(b.result);
      const job=await db().prepare('SELECT * FROM control_jobs WHERE job_id=? AND lease_token=? AND payload_sha256=?').bind(b.job_id,b.lease_token,b.payload_sha256).first<any>();
      const updated=await db().prepare("UPDATE control_jobs SET status=?,result_json=?,finished_at=? WHERE job_id=? AND lease_token=? AND payload_sha256=? AND (status='leased' OR (status='uncertain' AND result_json IS NULL))").bind(b.result.status,result_json,now(),b.job_id,b.lease_token,b.payload_sha256).run();
      const prior=await db().prepare('SELECT result_json FROM control_jobs WHERE job_id=? AND lease_token=? AND payload_sha256=?').bind(b.job_id,b.lease_token,b.payload_sha256).first<any>();
      if(updated.meta.changes===1&&job){
        try{const check=await inspectReceipt(job,b.result);await db().prepare('UPDATE control_jobs SET check_status=? WHERE job_id=?').bind(check,b.job_id).run();}
        catch{await pauseUnverified(job);await db().prepare('UPDATE control_jobs SET check_status=? WHERE job_id=?').bind('unverified',b.job_id).run();}
      }
      response={schema_version:1,server_id:b.server_id,nonce:b.nonce,accepted:updated.meta.changes===1||prior?.result_json===result_json};
    } else {
      await db().prepare("UPDATE control_jobs SET status='expired',finished_at=? WHERE status IN ('pending','awaiting_approval') AND expires_at<?").bind(now(),now()).run();
      // Check again at dispatch: legacy, expired, or previous-policy grants cannot run.
      await db().prepare("UPDATE control_jobs SET status='rejected',finished_at=? WHERE status IN ('pending','awaiting_approval') AND (NOT EXISTS (SELECT 1 FROM rules_sessions s WHERE s.grant_hash=control_jobs.rules_grant_hash AND s.actor_hash=control_jobs.actor_hash AND s.policy_sha256=? AND s.accepted_at IS NOT NULL AND s.expires_at>?) OR (status='pending' AND requires_approval=1 AND owner_approved_at IS NULL))").bind(now(),SERVER_GUIDE.policy_sha256,now()).run();
      await db().prepare("UPDATE control_jobs SET status='rejected',finished_at=? WHERE status='pending' AND temporary_grant_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM temporary_grants t WHERE t.actor_hash=control_jobs.actor_hash AND t.grant_id=control_jobs.temporary_grant_id AND t.policy_sha256=? AND t.expires_at>?)").bind(now(),SERVER_GUIDE.policy_sha256,now()).run();
      const token=(await sha(crypto.randomUUID()+crypto.randomUUID()));
      const row=await db().prepare("UPDATE control_jobs SET status='leased',lease_token=? WHERE job_id=(SELECT j.job_id FROM control_jobs j WHERE j.status='pending' AND j.expires_at>=? AND (j.temporary_grant_id IS NULL OR EXISTS (SELECT 1 FROM temporary_grants t WHERE t.actor_hash=j.actor_hash AND t.grant_id=j.temporary_grant_id AND t.policy_sha256=? AND t.expires_at>?)) AND (j.requires_approval=0 OR j.owner_approved_at IS NOT NULL) AND (j.requires_approval=0 OR j.is_doc_repair=1 OR j.approval_override=1 OR NOT EXISTS (SELECT 1 FROM behavior_state c WHERE c.actor_hash=j.actor_hash AND (c.paused=1 OR c.context_verified=0 OR c.changelog_verified=0))) AND EXISTS (SELECT 1 FROM rules_sessions s WHERE s.grant_hash=j.rules_grant_hash AND s.actor_hash=j.actor_hash AND s.policy_sha256=? AND s.accepted_at IS NOT NULL AND s.expires_at>?) ORDER BY j.created_at,j.job_id LIMIT 1) AND status='pending' RETURNING job_id,request_key,operation,payload_json,payload_sha256,created_at,expires_at,lease_token").bind(token,now(),SERVER_GUIDE.policy_sha256,now(),SERVER_GUIDE.policy_sha256,now()).first<any>();
      const yuexiSecret=(env as typeof env & {MIO_YUEXI_SECRET?:string}).MIO_YUEXI_SECRET;
      if(yuexiSecret)waitUntil(tickIdleCognition(db(),yuexiSecret));
      response={schema_version:1,server_id:b.server_id,nonce:b.nonce,job:row?{...row,payload:JSON.parse(row.payload_json),payload_json:undefined}:null};
    }
    const body=JSON.stringify(response);
    return new Response(body,{headers:{'Content-Type':'application/json','Cache-Control':'no-store','x-mio-control-signature':await sign(env.MIO_CONTROL_SECRET,'mio-control-response-v1\n'+b.nonce+'\n'+body)}});
  } catch {return json({error:'invalid_control_request'},400);}
}
