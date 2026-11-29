import {sha,canonical} from './control-protocol.mjs';
import {getYuexiGrant,yuexiGrantActive} from './yuexi-client.mjs';
import {callRemeTask} from './reme-task-client.mjs';
import {explicitMemoryWrite} from './write-intent.mjs';
import {runAutoMemory} from './auto-memory-runner.mjs';
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export async function remeChat({db,owner,secret,request,writeEnabled=false,background=/** @type {((promise: Promise<unknown>) => void) | null} */ (null),fetcher=fetch,clock=()=>Date.now()/1000,sleep=wait,delegateAuto=false}){
 const begin=clock();
 const writeAllowed=writeEnabled&&explicitMemoryWrite(request.message);
 const budget=writeAllowed?55:25;
 if(!yuexiGrantActive(await getYuexiGrant(db,owner),begin))return {state:'authorization_required',answer:null};
 const digest=await sha(canonical(request));
 const admitted=await db.prepare(`INSERT OR IGNORE INTO yuexi_chat_runs(owner,request_key,conversation,digest,state,created)
  VALUES(?,?,?,?,'running',?) RETURNING request_key`).bind(owner,request.request_key,request.conversation_id,digest,begin).first();
 const row=await db.prepare('SELECT * FROM yuexi_chat_runs WHERE owner=? AND request_key=?').bind(owner,request.request_key).first();
 if(row.digest!==digest)return {state:'request_key_conflict',answer:null};
 const op=(name,args)=>callRemeTask({db,owner,secret,name,args,enabled:true,internalChat:true,fetcher,clock});
 const save=async result=>{await db.prepare('UPDATE yuexi_chat_runs SET state=?,result_json=? WHERE owner=? AND request_key=?').bind(result.state,JSON.stringify(result),owner,request.request_key).run();return result;};
 const final=t=>({state:'done',answer:JSON.stringify({analysis:t.answer,finish_reason:'stop'}),
  memory_status:t.calls?.length?'included':'not_run',
  metrics:{model_calls:t.model_attempts||0,summary_calls:t.summary_calls||0,context_status:t.context_status||'unchanged',tool_calls:t.calls||[],elapsed_ms:Math.round((clock()-begin)*1000)},task_id:t.task_id});
 if(!admitted){
  if(row.result_json)return JSON.parse(row.result_json);
  // A retry only observes. It never becomes another autonomous runner.
  if(row.task_id){const t=await op('yuexi_task_status',{task_id:row.task_id});if(t.state==='done')return save(final(t));
   if(!['queued','running'].includes(t.state))return save({state:t.state,answer:null,task_id:row.task_id});}
  return {state:'running',answer:null,task_id:row.task_id};
 }
 let taskId;
 try{
  const internalKey='chat-'+(await sha(request.request_key)).slice(0,56);
  let t=await op('yuexi_task_submit',{request_key:internalKey,scope:writeAllowed?'write':'read',task:'[REME_CHAT_V1]\n'+JSON.stringify(request)});
  taskId=t.task_id;
  if(!taskId)return save({state:t.state,answer:null});
  await db.prepare('UPDATE yuexi_chat_runs SET task_id=? WHERE owner=? AND request_key=?').bind(taskId,owner,request.request_key).run();
  let observed=false;
  while(clock()-begin<budget){
   if(observed||t.accepted)t=await op('yuexi_task_status',{task_id:taskId});
   observed=true;
   if(t.state==='done'){
    if(!yuexiGrantActive(await getYuexiGrant(db,owner),clock()))return save({state:'authorization_required',answer:null});
    const result=await save(final(t));
    if(writeEnabled&&background&&!delegateAuto){
     background(runAutoMemory({db,owner,secret,sourceTaskId:t.auto_memory_ready===true?taskId:null,fetcher,clock,delegate:delegateAuto}));
    }
    return result;
   }
   if(!['queued','running'].includes(t.state))return save({state:t.error==='conversation_busy'?'conversation_busy':t.state,answer:null,task_id:taskId});
   if(t.state==='queued'){
    const r=await op('yuexi_task_run',{task_id:taskId,request_key:internalKey+'-'+t.step});
    if(r.state==='busy'){
     await op('yuexi_task_cancel',{task_id:taskId,request_key:internalKey+'-busy'});
     return save({state:'conversation_busy',answer:null,task_id:taskId});
    }
    if(['uncertain','authorization_required','cancelled'].includes(r.state))return save({state:r.state,answer:null,task_id:taskId});
   }
   await sleep(200);
  }
  await op('yuexi_task_cancel',{task_id:taskId,request_key:internalKey+'-timeout'});
  return save({state:'failed',answer:null,task_id:taskId,error:'chat_time_budget'});
 }catch{
  // A lost response must not dispatch another model call under a fresh key.
  if(taskId){try{await op('yuexi_task_cancel',{task_id:taskId,request_key:'chat-stop-'+(await sha(request.request_key)).slice(0,50)});}catch{}}
  return save({state:'uncertain',answer:null,...(taskId?{task_id:taskId}:{})});
 }
}
