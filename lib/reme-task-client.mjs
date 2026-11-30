import {exact,sha,canonical} from './control-protocol.mjs';
import {remeExchange} from './reme-transport.mjs';
const key=/^[A-Za-z0-9_-]{8,80}$/,id=/^[a-f0-9]{32}$/;
const names=['yuexi_task_submit','yuexi_task_status','yuexi_task_run','yuexi_task_cancel'];
export function normalizeReme(name,a,internalChat=false){
 if(!names.includes(name))throw Error('invalid_operation');
 exact(a,name==='yuexi_task_submit'?['request_key','task','scope']:name==='yuexi_task_status'?['task_id']:['request_key','task_id']);
 if(name!=='yuexi_task_status'&&(!key.test(a.request_key)||typeof a.request_key!=='string'))throw Error('invalid_arguments');
 if(name==='yuexi_task_submit'){
  if(typeof a.task!=='string'||!a.task.trim()||new TextEncoder().encode(a.task).length>(internalChat?6000:3000)||!['read','write'].includes(a.scope))throw Error('invalid_arguments');
 }else if(typeof a.task_id!=='string'||!id.test(a.task_id))throw Error('invalid_arguments');
 return a;
}
const getGrant=(db,owner)=>db.prepare('SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?').bind(owner).first();
const active=(g,now)=>g&&g.enabled===1&&(g.limited===0||g.expires>now);
const lease=(g,now)=>({epoch:g.revision+1,active:true,expires:Math.min(now+5,g.limited===0?now+5:g.expires)});
const scheduleTick='[YUEXI_SCHEDULE_TICK_V1]';
const scheduleStates=['no_due','capacity','blocked'];
const denied=()=>({state:'authorization_required',answer:null});
const getTask=(db,owner,jid)=>db.prepare('SELECT * FROM reme_tasks WHERE owner=? AND job_id=?').bind(owner,jid).first();
export async function invalidateReme({db,owner,secret,fetcher=fetch,clock=()=>Date.now()/1000,delegate=false}){
 const g=await getGrant(db,owner);if(!g)return;
 await db.prepare(`INSERT INTO reme_revocations(owner,epoch,delivered) VALUES(?,?,0)
  ON CONFLICT(owner) DO UPDATE SET epoch=excluded.epoch,delivered=0 WHERE excluded.epoch>reme_revocations.epoch`).bind(owner,g.revision+1).run();
 await db.prepare("UPDATE reme_tasks SET state='cancelled' WHERE owner=? AND epoch<>? AND state NOT IN ('done','uncertain','failed','cancelled')").bind(owner,g.revision+1).run();
 try{
  await remeExchange({secret,owner,phase:'invalidate',grant:{epoch:g.revision+1,active:active(g,clock()),expires:active(g,clock())?lease(g,clock()).expires:0},fetcher,clock,timeoutMs:2000});
  if(delegate && active(g,clock())){
   const current=await getGrant(db,owner);
   if(current?.revision!==g.revision||!active(current,clock()))return;
   await remeExchange({secret,owner,phase:'delegate_owner',grant:lease(current,clock()),
    payload:{owner_expires:current.limited===0?null:current.expires},fetcher,clock,timeoutMs:2000});
  }
  await db.prepare('UPDATE reme_revocations SET delivered=1 WHERE owner=? AND epoch=?').bind(owner,g.revision+1).run();
 }catch(error){
  if(delegate)throw error; // Do not acknowledge a local revocation before Yuexi confirms it.
 }
}
// The remote queue hashes Python's JSON array representation, with a space after the comma.
export async function reconcileRemeChat({db,owner,secret,requestKey,fetcher=fetch,clock=()=>Date.now()/1000}){
 const row=await db.prepare('SELECT * FROM reme_tasks WHERE owner=? AND request_key=?').bind(owner,requestKey).first();
 if(!row)return {state:'not_submitted'};
 const grant=await getGrant(db,owner);
 if(!active(grant,clock())||row.epoch!==grant.revision+1)return denied();
 if(!row.question.startsWith('[REME_CHAT_V1]\n'))throw Error('reme_invalid_response');
 const payloadDigest=await sha(`[${JSON.stringify(row.question)}, ${JSON.stringify(row.scope)}]`);
 const result=await remeExchange({secret,owner,phase:'chat_reconcile',grant:lease(grant,clock()),
  payload:{request_key:requestKey,payload_digest:payloadDigest},fetcher,clock});
 if(result.state==='done'||result.state==='unstarted'){
  if(typeof result.task_id!=='string'||!id.test(result.task_id)||(row.job_id&&row.job_id!==result.task_id))throw Error('reme_invalid_response');
  if(result.state==='done'){
   await db.prepare('UPDATE reme_tasks SET job_id=?,state=?,receipt_json=? WHERE owner=? AND request_key=? AND epoch=?')
    .bind(result.task_id,result.state,JSON.stringify(result),owner,requestKey,row.epoch).run();
  }
 }
 return {...result,question:row.question,scope:row.scope};
}
export async function callRemeTask({db,owner,secret,name,args,enabled=false,internalChat=false,resumeChatAdmission=false,fetcher=fetch,clock=()=>Date.now()/1000}){
 const expectedStep=internalChat&&name==='yuexi_task_run'?args.expected_step:undefined;
 if(expectedStep!==undefined){
  const {expected_step,...request}=args;
  args=request;
 }
 normalizeReme(name,args,internalChat);
 if(!enabled)return {state:'disabled',answer:null};
 const pending=await db.prepare('SELECT epoch FROM reme_revocations WHERE owner=? AND delivered=0').bind(owner).first();
 if(pending)await invalidateReme({db,owner,secret,fetcher,clock});
 let g=await getGrant(db,owner);const now=()=>clock();
 if(!active(g,now())){await invalidateReme({db,owner,secret,fetcher,clock});return denied();}
 const exchange=(phase,payload,grant=lease(g,now()))=>remeExchange({secret,owner,phase,payload,grant,fetcher,clock});
 if(name==='yuexi_task_submit'){
  if((args.task.startsWith('[YUEXI_AUTO_MEMORY_V1]') || args.task==='[YUEXI_IDLE_COGNITION_V1]' || args.task===scheduleTick || args.task==='[YUEXI_SCHEDULE_EVENTS_V1]') && !internalChat)throw Error('invalid_arguments');
  const hash=await sha(canonical([args.task,args.scope]));
  await db.prepare(`INSERT OR IGNORE INTO reme_tasks(owner,request_key,payload_sha256,question,scope,epoch,state)
   SELECT ?,?,?,?,?,revision+1,'submitting' FROM yuexi_grants WHERE owner=? AND enabled=1 AND(limited=0 OR expires>?)`)
   .bind(owner,args.request_key,hash,args.task,args.scope,owner,now()).run();
  const row=await db.prepare('SELECT * FROM reme_tasks WHERE owner=? AND request_key=?').bind(owner,args.request_key).first();
  if(!row)return denied();
  if(row.payload_sha256!==hash)return {state:'request_key_conflict',answer:null};
  if(row.epoch!==g.revision+1)return denied();
  if(row.state==='disabled'&&args.task==='[YUEXI_IDLE_COGNITION_V1]')return {state:'disabled'};
  if(args.task===scheduleTick&&scheduleStates.includes(row.state))return {state:row.state};
  if(row.job_id&&!(internalChat&&resumeChatAdmission&&args.task.startsWith('[REME_CHAT_V1]\n')))return {state:row.state,task_id:row.job_id,scope:row.scope,accepted:true};
  const r=await exchange('submit',{request_key:args.request_key,question:args.task,scope:args.scope});
  if(internalChat&&args.task===scheduleTick&&scheduleStates.includes(r.state)){
   await db.prepare('UPDATE reme_tasks SET state=? WHERE owner=? AND request_key=? AND job_id IS NULL').bind(r.state,owner,args.request_key).run();
   return r;
  }
  if(r.state==='disabled'&&internalChat&&args.task==='[YUEXI_IDLE_COGNITION_V1]'){
   await db.prepare("UPDATE reme_tasks SET state='disabled' WHERE owner=? AND request_key=? AND job_id IS NULL").bind(owner,args.request_key).run();
   return r;
  }
  if(r.state==='disabled'&&internalChat&&args.task.startsWith('[YUEXI_AUTO_MEMORY_V1]'))return r;
  if(!id.test(r.task_id)||r.scope!==args.scope)throw Error('reme_invalid_response');
  if(args.task===scheduleTick){
   await db.batch([
    db.prepare('UPDATE OR IGNORE reme_tasks SET job_id=?,state=?,receipt_json=? WHERE owner=? AND request_key=?').bind(r.task_id,r.state,JSON.stringify(r),owner,args.request_key),
    db.prepare('DELETE FROM reme_tasks WHERE owner=? AND request_key=? AND job_id IS NULL').bind(owner,args.request_key),
   ]);
   return r;
  }
  await db.prepare('UPDATE reme_tasks SET job_id=?,state=?,receipt_json=? WHERE owner=? AND request_key=?').bind(r.task_id,r.state,JSON.stringify(r),owner,args.request_key).run();
  return r;
 }
 const task=await getTask(db,owner,args.task_id);if(!task)throw Error('reme_not_found');
 if(task.epoch!==g.revision+1&&name!=='yuexi_task_status')return denied();
 if(name==='yuexi_task_status'||name==='yuexi_task_cancel'){
  const r=await exchange(name==='yuexi_task_status'?'status':'cancel',{task_id:args.task_id,...(name==='yuexi_task_cancel'?{request_key:args.request_key}:{})});
  await db.prepare('UPDATE reme_tasks SET state=?,receipt_json=? WHERE owner=? AND job_id=?').bind(r.state,JSON.stringify(r),owner,args.task_id).run();return r;
 }
 const hash=await sha(canonical([args.task_id]));
 const old=await db.prepare('SELECT * FROM reme_runs WHERE owner=? AND request_key=?').bind(owner,args.request_key).first();
 if(old){
  if(old.payload_sha256!==hash)return {state:'request_key_conflict',answer:null};
  // Never retry an ambiguous commit. Status is observational and never generates.
  return exchange('status',{task_id:args.task_id});
 }
 const nonce=crypto.randomUUID().replaceAll('-','');
 const inserted=await db.prepare("INSERT OR IGNORE INTO reme_runs(owner,request_key,job_id,payload_sha256,epoch,nonce,state) VALUES(?,?,?,?,?,?,'preparing') RETURNING nonce")
  .bind(owner,args.request_key,args.task_id,hash,g.revision+1,nonce).first();
 if(!inserted)return exchange('status',{task_id:args.task_id});
 try{
  const prep=await exchange('prepare',{task_id:args.task_id,request_key:args.request_key,nonce});
  if(prep.state!=='prepared')return prep;
  if(prep.task_id!==args.task_id||prep.scope!==task.scope||!id.test(prep.preparation_id)||!/^[a-f0-9]{64}$/.test(prep.digest)||!Number.isInteger(prep.step))throw Error('reme_invalid_response');
  if(expectedStep!==undefined&&expectedStep!==prep.step)throw Error('reme_invalid_response');
  await db.prepare("UPDATE reme_runs SET state='prepared',preparation_json=? WHERE owner=? AND request_key=? AND state='preparing'").bind(JSON.stringify(prep),owner,args.request_key).run();
  g=await getGrant(db,owner);if(!active(g,now())||g.revision+1!==task.epoch)return denied();
  const permit={owner,job:args.task_id,epoch:task.epoch,step:prep.step,scope:task.scope,nonce,expires:Math.min(now()+5,g.limited===0?now()+5:g.expires,prep.expires)};
  const consumed=await db.prepare(`UPDATE reme_runs SET state='committing' WHERE owner=? AND request_key=? AND state='prepared' AND epoch=?
   AND EXISTS(SELECT 1 FROM yuexi_grants g WHERE g.owner=reme_runs.owner AND g.revision+1=reme_runs.epoch AND g.enabled=1 AND(g.limited=0 OR g.expires>=?)) AND ?>? RETURNING nonce`)
   .bind(owner,args.request_key,task.epoch,permit.expires,permit.expires,now()).first();
  if(!consumed)return denied();
  const r=await exchange('commit',{task_id:args.task_id,request_key:args.request_key,preparation_id:prep.preparation_id,digest:prep.digest,permit},lease(g,now()));
  await db.prepare("UPDATE reme_runs SET state='acknowledged',receipt_json=? WHERE owner=? AND request_key=?").bind(JSON.stringify(r),owner,args.request_key).run();return r;
 }catch{
  await db.prepare("UPDATE reme_runs SET state='uncertain' WHERE owner=? AND request_key=?").bind(owner,args.request_key).run();
  return {state:'uncertain',task_id:args.task_id,answer:null};
 }
}
