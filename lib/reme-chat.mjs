import {sha,canonical} from './control-protocol.mjs';
import {getYuexiGrant,yuexiGrantActive} from './yuexi-client.mjs';
import {callRemeTask,reconcileRemeChat} from './reme-task-client.mjs';
import {explicitMemoryWrite} from './write-intent.mjs';
import {runAutoMemory} from './auto-memory-runner.mjs';

const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const activeStates=['queued','running'];
const diagnosticCodes=new Set(['reme_not_found','reme_denied','reme_conflict','reme_expired','reme_busy',
 'reme_refused','reme_transport_refused','reme_invalid_response','reme_request_size','reme_response_size']);

export async function remeChat({db,owner,secret,request,writeEnabled=false,background=/** @type {((promise: Promise<unknown>) => void) | null} */ (null),fetcher=fetch,clock=()=>Date.now()/1000,sleep=wait,delegateAuto=false}){
 const begin=clock();
 const writeAllowed=writeEnabled&&explicitMemoryWrite(request.message);
 const budget=writeAllowed?55:25;
 const authorized=async()=>yuexiGrantActive(await getYuexiGrant(db,owner),clock());
 if(!await authorized())return {state:'authorization_required',answer:null};
 const digest=await sha(canonical(request));
 const requestKey=request.request_key;
 const conversation=request.conversation_id;
 const internalKey='chat-'+(await sha(requestKey)).slice(0,56);
 const runner=crypto.randomUUID();
 const runKey=step=>internalKey+'-'+step;
 await db.prepare(`INSERT OR IGNORE INTO yuexi_chat_runs(owner,request_key,conversation,digest,state,created)
  VALUES(?,?,?,?,'waiting',?)`).bind(owner,requestKey,conversation,digest,begin).run();
 const read=()=>db.prepare('SELECT * FROM yuexi_chat_runs WHERE owner=? AND request_key=?').bind(owner,requestKey).first();
 const row=await read();
 if(row.digest!==digest)return {state:'request_key_conflict',answer:null};
 const cached=entry=>entry.result_json&&entry.state!=='uncertain'?JSON.parse(entry.result_json):null;
 if(cached(row))return cached(row);

 // D1 serializes the claim statement. The owner/conversation predicate also
 // orders requests from different Worker instances by arrival in this ledger.
 const claim=()=>db.prepare(`UPDATE yuexi_chat_runs AS current SET runner=?,runner_expires=?
  WHERE owner=? AND request_key=? AND state IN ('waiting','running','uncertain')
  AND (runner IS NULL OR runner_expires<=?)
  AND (state<>'running' OR runner IS NOT NULL OR created+55<=?)
  AND NOT EXISTS(SELECT 1 FROM yuexi_chat_runs AS earlier
   WHERE earlier.owner=current.owner AND earlier.conversation=current.conversation AND earlier.request_key<>current.request_key
   AND (earlier.runner_expires>? OR
    (earlier.state='running' AND earlier.runner IS NULL AND earlier.created+55>?) OR
    (earlier.state='waiting' AND earlier.created+55>? AND earlier.rowid<current.rowid)))
  RETURNING state, task_id`).bind(runner,clock()+120,owner,requestKey,clock(),clock(),clock(),clock(),clock()).first();
 let claimed=await claim();
 while(!claimed){
  const latest=await read();
  const result=cached(latest);
  if(result)return result;
  if(row.state!=='waiting'||latest.runner||clock()-begin>=budget){
   return {state:latest.state==='waiting'?'queued':latest.state,answer:null,task_id:latest.task_id};
  }
  await sleep(200);
  claimed=await claim();
 }
 const scoped={db,owner,secret,fetcher,clock};
 const op=(name,args,resumeChatAdmission=false)=>callRemeTask({...scoped,name,args,enabled:true,internalChat:true,resumeChatAdmission});
 let taskId=claimed.task_id;
 let delegated=false;
 const save=async result=>{
  await db.prepare('UPDATE yuexi_chat_runs SET state=?,task_id=?,result_json=?,runner=NULL,runner_expires=NULL WHERE owner=? AND request_key=? AND runner=?')
   .bind(result.state,taskId??null,JSON.stringify(result),owner,requestKey,runner).run();
  return result;
 };
 const failure=(state,phase,error)=>save({state,answer:null,...(taskId?{task_id:taskId}:{}),phase,...(error?{error}:{})});
 const deferred=async phase=>{
  const receipt=await failure('uncertain',phase,'chat_wait_elapsed');
  return {...receipt,state:'running'};
 };
 const finish=async t=>{
  if(!await authorized())return failure('authorization_required','result');
  const result=await save({state:'done',answer:JSON.stringify({analysis:t.answer,finish_reason:'stop'}),
   memory_status:t.calls?.length?'included':'not_run',
   metrics:{model_calls:t.model_attempts||0,summary_calls:t.summary_calls||0,context_status:t.context_status||'unchanged',tool_calls:t.calls||[],elapsed_ms:Math.round((clock()-begin)*1000)},task_id:t.task_id});
  if(writeEnabled&&background&&!delegateAuto){
   background(runAutoMemory({db,owner,secret,sourceTaskId:t.auto_memory_ready===true?taskId:null,fetcher,clock,delegate:delegateAuto}));
  }
  return result;
 };

 let phase='submit';
 try{
  let task='[REME_CHAT_V1]\n'+JSON.stringify(request);
  let scope=writeAllowed?'write':'read';
  let resumeAdmission=false;
  let recoveryRunKey;
  if(claimed.state!=='waiting'){
   phase='reconcile';
   const reconciled=await reconcileRemeChat({...scoped,requestKey:internalKey});
   taskId=reconciled.task_id??taskId;
   if(reconciled.state==='done')return finish(reconciled);
   if(reconciled.state==='authorization_required'||reconciled.state==='request_key_conflict'){
    return failure(reconciled.state,phase);
   }
   if(!['not_submitted','not_found','unstarted'].includes(reconciled.state)||reconciled.state==='not_found'&&taskId){
    if(claimed.task_id){
     const observed=await op('yuexi_task_status',{task_id:claimed.task_id});
     if(observed.state==='done')return finish(observed);
     if(observed.delegated_chat===true&&activeStates.includes(observed.state))return deferred(phase);
    }
    return failure('uncertain',phase,'execution_unconfirmed');
   }
   if(reconciled.question){
    task=reconciled.question;
    scope=reconciled.scope;
   }
   if(scope==='write'&&!writeAllowed)return failure('authorization_required',phase);
   resumeAdmission=reconciled.state==='unstarted';
   if(resumeAdmission){
    const oldRun=await db.prepare('SELECT state FROM reme_runs WHERE owner=? AND request_key=?')
     .bind(owner,runKey(0)).first();
    if(oldRun)recoveryRunKey=runKey(0)+'-resume';
   }
  }
  phase='submit';
  await db.prepare("UPDATE yuexi_chat_runs SET state='running' WHERE owner=? AND request_key=? AND runner=?")
   .bind(owner,requestKey,runner).run();
  let t=await op('yuexi_task_submit',{request_key:internalKey,scope,task},resumeAdmission);
  if(!t.task_id)return failure(t.state,phase);
  if(taskId&&taskId!==t.task_id)return failure('uncertain',phase,'reme_invalid_response');
  taskId=t.task_id;
  delegated=t.delegated_chat===true;
  await db.prepare('UPDATE yuexi_chat_runs SET task_id=? WHERE owner=? AND request_key=? AND runner=?').bind(taskId,owner,requestKey,runner).run();
  let observed=false;
  const busyRetries=new Map();
  const keyForStep=async step=>{
   const base=(step===0&&recoveryRunKey)||runKey(step);
   let attempt=busyRetries.get(base)??0;
   for(;;){
    const key=attempt===0?base:base+'-b'+attempt;
    const previous=await db.prepare("SELECT receipt_json FROM reme_runs WHERE owner=? AND request_key=? AND state='acknowledged'").bind(owner,key).first();
    if(!previous?.receipt_json||JSON.parse(previous.receipt_json).state!=='busy'){
     busyRetries.set(base,attempt);
     return key;
    }
    // A signed busy commit returned before the bridge consumed its permit.
    attempt++;
   }
  };
  while(clock()-begin<budget){
   phase='status';
   if(observed||t.accepted)t=await op('yuexi_task_status',{task_id:taskId});
   observed=true;
   delegated=delegated||t.delegated_chat===true;
   if(t.state==='done')return finish(t);
   if(!activeStates.includes(t.state))return failure(t.state,phase,t.error==='conversation_busy'?'conversation_busy':undefined);
   if(t.state==='queued'&&!delegated){
    phase='run';
    const r=await op('yuexi_task_run',{task_id:taskId,request_key:await keyForStep(t.step),expected_step:t.step});
    if(['uncertain','authorization_required','cancelled'].includes(r.state))return failure(r.state,phase);
    if(r.state==='busy'){
     await sleep(1000);
     continue;
    }
    // An ambiguous prior permit is observed through status. A new key would
    // bypass the run ledger's at-most-once protection.
   }
   await sleep(200);
  }
  if(delegated)return deferred(phase);
  return failure('uncertain',phase,'chat_time_budget');
 }catch(error){
  const code=error instanceof Error?error.message:'';
  return failure('uncertain',phase,diagnosticCodes.has(code)?code:'chat_interrupted');
 }
}
