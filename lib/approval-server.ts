import {env} from 'cloudflare:workers';
import {actor} from './control-server';
import {sha,sign,verify,uuid} from './control-protocol.mjs';
import {SERVER_GUIDE} from './server-guide.generated.mjs';
import {documentEvidence,sameOriginApproval,validApprovalDescription} from './behavior.mjs';
import {readBody} from './mio-server';
const now=()=>Math.floor(Date.now()/1000);
function db(){if(!env.DB)throw Error('storage_unavailable');return env.DB;}
export async function audit(owner:string,id:string,event:string){
  await db().prepare('INSERT INTO control_audit(event_id,actor_hash,job_id,event,at) VALUES(?,?,?,?,?)').bind(crypto.randomUUID(),owner,id,event,now()).run();
  // At most 1000 small metadata records globally. No commands, paths, outputs or tokens.
  await db().prepare('DELETE FROM control_audit WHERE event_id NOT IN (SELECT event_id FROM control_audit ORDER BY at DESC,event_id DESC LIMIT 1000)').run();
}
export async function approvalView(request:Request){
  const owner=await actor(request);
  const rows=await db().prepare("SELECT job_id,operation,payload_json,payload_sha256,status,expires_at,requested_at,is_doc_repair,approval_description FROM control_jobs WHERE actor_hash=? AND status='awaiting_approval' AND expires_at>? ORDER BY requested_at LIMIT 10").bind(owner,now()).all<any>();
  const state=await db().prepare('SELECT changed_at,context_verified,changelog_verified,paused FROM behavior_state WHERE actor_hash=?').bind(owner).first<any>();
  const exp=now()+600;
  const history=await db().prepare('SELECT job_id,event,at FROM control_audit WHERE actor_hash=? ORDER BY at DESC,event_id DESC LIMIT 20').bind(owner).all<any>();
  return {state,history:history.results,jobs:await Promise.all(rows.results.map(async row=>({...row,description_valid:validApprovalDescription(row.approval_description),payload:JSON.parse(row.payload_json),csrf_expires:exp,csrf:await sign(env.MIO_CONTROL_SECRET,'owner-approval-v2\n'+owner+'\n'+row.job_id+'\n'+row.payload_sha256+'\n'+await sha(row.approval_description??'')+'\n'+exp)})))};
}
export async function decideApproval(request:Request){
  if(!sameOriginApproval(request))throw Error('approval_origin_denied');
  const owner=await actor(request);
  if(!request.headers.get('content-type')?.startsWith('application/x-www-form-urlencoded'))throw Error('invalid_approval');
  const form=new URLSearchParams(await readBody(request,8192));
  const id=form.get('job_id'),decision=form.get('decision'),exp=Number(form.get('csrf_expires')),csrf=form.get('csrf');
  if(typeof id!=='string'||!uuid.test(id)||!['approve','reject'].includes(String(decision))||!Number.isSafeInteger(exp)||exp<now()||exp>now()+610||typeof csrf!=='string')throw Error('invalid_approval');
  const row=await db().prepare("SELECT payload_sha256,rules_grant_hash,is_doc_repair,approval_description FROM control_jobs WHERE job_id=? AND actor_hash=? AND status='awaiting_approval' AND expires_at>?").bind(id,owner,now()).first<any>();
  if(!row||!await verify(env.MIO_CONTROL_SECRET,'owner-approval-v2\n'+owner+'\n'+id+'\n'+row.payload_sha256+'\n'+await sha(row.approval_description??'')+'\n'+exp,csrf))throw Error('invalid_approval');
  const override=form.get('override_checks')==='yes';
  if(decision==='reject'){
    await db().prepare("UPDATE control_jobs SET status='rejected',finished_at=? WHERE job_id=? AND actor_hash=? AND status='awaiting_approval'").bind(now(),id,owner).run();
    await audit(owner,id,'owner_rejected');return;
  }
  if(!validApprovalDescription(row.approval_description))throw Error('approval_description_required');
  const active=await db().prepare('SELECT 1 FROM rules_sessions WHERE actor_hash=? AND grant_hash=? AND policy_sha256=? AND accepted_at IS NOT NULL AND expires_at>?').bind(owner,row.rules_grant_hash,SERVER_GUIDE.policy_sha256,now()).first();
  if(!active)throw Error('rules_acceptance_expired');
  const state=await db().prepare('SELECT paused,context_verified,changelog_verified FROM behavior_state WHERE actor_hash=?').bind(owner).first<any>();
  if(state&&(state.paused||!state.context_verified||!state.changelog_verified)&&!row.is_doc_repair&&!override)throw Error('checks_need_review');
  // Reset dispatch TTL on approval; the signed agent continues using the original protocol.
  const updated=await db().prepare("UPDATE control_jobs SET status='pending',created_at=?,expires_at=?,owner_approved_at=?,approval_override=? WHERE job_id=? AND actor_hash=? AND status='awaiting_approval' AND expires_at>?").bind(now(),now()+180,now(),override?1:0,id,owner,now()).run();
  if(updated.meta.changes!==1)throw Error('approval_already_used');
  await audit(owner,id,override?'owner_approved_exception':'owner_approved');
}
export async function pauseUnverified(job:any){
  const context=SERVER_GUIDE.documents.find(d=>d.name==='AI_CONTEXT.md')!.sha256;
  const log=SERVER_GUIDE.documents.find(d=>d.name==='CHANGELOG.md')!.sha256;
  await db().prepare('INSERT INTO behavior_state(actor_hash,changed_at,context_hash,changelog_hash,context_verified,changelog_verified,paused) VALUES(?,?,?,?,0,0,1) ON CONFLICT(actor_hash) DO UPDATE SET paused=1').bind(job.actor_hash,now(),context,log).run();
}
export async function inspectReceipt(job:any,result:any){
  const payload=JSON.parse(job.payload_json);
  let issue=false;
  if(job.operation==='write_file'&&result.status==='succeeded'){
    const expected=await sha(payload.content);
    const data=result.data;
    const backupRoot=payload.as_root?'/var/lib/mio-core-control/backups/':'/home/admin/.local/state/mio-core-control/backups/';
    const validBackup=typeof data?.backup_path==='string'&&data.backup_path.startsWith(backupRoot)&&data.backup_path.endsWith('.bak')&&uuid.test(data.backup_path.slice(backupRoot.length,-4));
    issue=!data||data.path!==payload.path||data.sha256!==expected||data.created!==(payload.expected_sha256==='absent')||(payload.expected_sha256!=='absent'&&!validBackup);
  }
  const mutating=job.requires_approval&&!(job.operation==='read_file')&&!job.is_doc_repair;
  if(mutating||issue){
    const context=SERVER_GUIDE.documents.find(d=>d.name==='AI_CONTEXT.md')!.sha256;
    const log=SERVER_GUIDE.documents.find(d=>d.name==='CHANGELOG.md')!.sha256;
    await db().prepare('INSERT INTO behavior_state(actor_hash,changed_at,context_hash,changelog_hash,context_verified,changelog_verified,paused) VALUES(?,?,?,?,0,0,?) ON CONFLICT(actor_hash) DO UPDATE SET changed_at=excluded.changed_at,context_verified=0,changelog_verified=0,paused=max(behavior_state.paused,excluded.paused)').bind(job.actor_hash,now(),context,log,issue||result.status==='uncertain'?1:0).run();
  }
  const state=await db().prepare('SELECT * FROM behavior_state WHERE actor_hash=?').bind(job.actor_hash).first<any>();
  if(state&&!issue&&['read_file','write_file'].includes(job.operation)){
    const evidence=documentEvidence(payload,result,state.changed_at);
    if(evidence&&evidence.hash===await sha(evidence.content)){
      const before=evidence.index===0?state.context_hash:state.changelog_hash;
      if(evidence.hash!==before){
        // Only fixed column names chosen by the server, never request interpolation.
        const query=evidence.index===0?'UPDATE behavior_state SET context_hash=?,context_verified=1 WHERE actor_hash=?':'UPDATE behavior_state SET changelog_hash=?,changelog_verified=1 WHERE actor_hash=?';
        await db().prepare(query).bind(evidence.hash,job.actor_hash).run();
      }
    }
  }
  await audit(job.actor_hash,job.job_id,issue?'receipt_check_failed':result.status==='uncertain'?'uncertain':mutating?'documentation_required':'receipt_checked');
  return issue?'failed':mutating?'documentation_required':'evidence_checked';
}
