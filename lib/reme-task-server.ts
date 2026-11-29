import {env} from 'cloudflare:workers';
import {actor} from './control-server';
import {callRemeTask,invalidateReme} from './reme-task-client.mjs';
import {testRemeAuthorization} from './reme-acceptance.mjs';
import {contextSettings} from './context-settings';
import {readMemoryLayer} from './memory-layer-server';
import {CONCURRENCY_QUESTION,l32ConcurrencyAcceptance} from './l32-concurrency-acceptance.mjs';
const key={type:'string',pattern:'^[A-Za-z0-9_-]{8,80}$'};
const id={type:'string',pattern:'^[a-f0-9]{32}$'};
export const REME_TASK_TOOLS=[
 {name:'yuexi_memory_layer_read',description:'读取本人指定记忆层。L3.1 和 L4 需要会话编号；L4 可用 before 翻页。L3.2 返回用量与待维护状态。L3.3 返回只读交接留言。',inputSchema:{type:'object',additionalProperties:false,required:['layer'],properties:{layer:{enum:['L0','L1','L2','L3.1','L3.2','L3.3','L4']},conversation:{type:'string',pattern:'^[A-Za-z0-9_-]{8,80}$'},before:{type:'integer',minimum:1}}},annotations:{readOnlyHint:true,idempotentHint:true}},
 {name:'yuexi_task_submit',description:'提交月汐持久记忆任务。read只读，write用于用户明确要求的创建、更新、回收或恢复；不自动提取。返回编号不等于完成，每阶段仍需短时许可。',inputSchema:{type:'object',additionalProperties:false,required:['request_key','task','scope'],properties:{request_key:key,task:{type:'string',maxLength:3000},scope:{enum:['read','write']}}},annotations:{readOnlyHint:false,idempotentHint:true}},
 {name:'yuexi_task_status',description:'只读查询本人任务及持久回执，不调用模型、不执行记忆操作。',inputSchema:{type:'object',additionalProperties:false,required:['task_id'],properties:{task_id:id}},annotations:{readOnlyHint:true}},
 {name:'yuexi_task_run',description:'在当前独立授权下，为任务的下一个模型或工具阶段签发最长5秒的一次性执行许可。异步返回；未确认时复用原请求键，只查询结果，不盲目重放。每阶段需要新许可。',inputSchema:{type:'object',additionalProperties:false,required:['task_id','request_key'],properties:{task_id:id,request_key:key}},annotations:{readOnlyHint:false,idempotentHint:true}},
 {name:'yuexi_task_cancel',description:'取消本人任务，停止后续模型及记忆操作；已发出的模型请求不保证立即中断。',inputSchema:{type:'object',additionalProperties:false,required:['task_id','request_key'],properties:{task_id:id,request_key:key}},annotations:{readOnlyHint:false,idempotentHint:true}}
];
export async function remeTaskTool(request:Request,name:string,args:unknown){
 const owner=await actor(request);
 const b=env as typeof env & {MIO_YUEXI_SECRET?:string;MIO_REME_TASKS?:string};
 if(!b.MIO_YUEXI_SECRET)throw Error('yuexi_unavailable');
 if(name==='yuexi_memory_layer_read')return readMemoryLayer(owner,args);
 if(name==='yuexi_context_settings')return contextSettings(owner,(args as {settings?:unknown})?.settings??null);
 if(name==='yuexi_task_acceptance')return testRemeAuthorization({db:b.DB,owner,secret:b.MIO_YUEXI_SECRET,args,enabled:b.MIO_REME_TASKS==='synthetic-v1'});
 if(b.MIO_REME_TASKS==='readonly-v1'&&name==='yuexi_task_submit'&&(args as {scope?:string})?.scope!=='read')return {state:'read_only',answer:null};
 if(name==='yuexi_task_submit'&&(args as {task?:string})?.task===CONCURRENCY_QUESTION){
  if(!['readonly-v1','formal-v1'].includes(b.MIO_REME_TASKS||''))return {state:'disabled',answer:null};
  return l32ConcurrencyAcceptance({db:b.DB,owner,secret:b.MIO_YUEXI_SECRET,args});
 }
 return callRemeTask({db:b.DB,owner,secret:b.MIO_YUEXI_SECRET,name,args,enabled:['synthetic-v1','readonly-v1','formal-v1'].includes(b.MIO_REME_TASKS||'')});
}
export async function notifyRemeGrantChange(owner:string){
 const b=env as typeof env & {MIO_YUEXI_SECRET?:string};
 if(b.MIO_YUEXI_SECRET)await invalidateReme({db:b.DB,owner,secret:b.MIO_YUEXI_SECRET,delegate:(b as typeof b & {MIO_YUEXI_DELEGATED_TASKS?:string}).MIO_YUEXI_DELEGATED_TASKS==='1'});
}
