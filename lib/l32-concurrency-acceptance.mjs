import {callRemeTask} from './reme-task-client.mjs';
import {remeChat} from './reme-chat.mjs';

export const CONCURRENCY_QUESTION='[YUEXI_L32_CONCURRENCY_ACCEPTANCE_V1]';

// One owner-requested acceptance run, using the ordinary chat runner and permits.
export async function l32ConcurrencyAcceptance({db,owner,secret,args,call=callRemeTask,chat=remeChat}) {
  if(args.scope!=='read'||args.task!==CONCURRENCY_QUESTION||
     !/^[A-Za-z0-9_-]{8,48}$/.test(args.request_key))throw Error('invalid_arguments');
  const key=args.request_key;
  const op=(name,args)=>call({db,owner,secret,name,args,enabled:true});
  const preview=await op('yuexi_task_submit',{
    request_key:key+'-preview',scope:'read',task:'[YUEXI_L3_MAINTENANCE_PREVIEW_V1]'
  });
  if(!preview.task_id)return preview;
  let dispatched=null;
  const reply=await chat({db,owner,secret,writeEnabled:false,
    request:{operation:'chat',conversation_id:key+'-chat',request_key:key+'-chat',
      message:'正常聊天并发验收，请只回答「我在，Clem。」不要保存记忆或调用记忆整理。'},
    sleep:async ms=>{
      // The normal chat runner has submitted its first stage at this point.
      if(!dispatched&&preview.state==='queued'&&preview.step===0)
        dispatched=op('yuexi_task_run',{task_id:preview.task_id,request_key:key+'-preview-0'});
      await new Promise(resolve=>setTimeout(resolve,ms));
    }
  });
  if(dispatched)await dispatched;
  const result=await op('yuexi_task_status',{task_id:preview.task_id});
  return {...result,concurrency_chat:{task_id:reply.task_id,state:reply.state},
    acceptance:'l32_normal_chat_overlap_v1'};
}
