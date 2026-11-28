import test from 'node:test';
import assert from 'node:assert/strict';
import {l32ConcurrencyAcceptance,CONCURRENCY_QUESTION} from '../lib/l32-concurrency-acceptance.mjs';

test('concurrency acceptance uses normal read chat and separate signed task phases',async()=>{
  const calls=[];
  let chatStarted=false;
  const call=async req=>{
    calls.push(req);
    assert.equal(req.owner,'owner');
    if(req.name==='yuexi_task_submit'){
      assert.equal(req.args.scope,'read');
      return {task_id:'preview',state:'queued',step:0};
    }
    if(req.name==='yuexi_task_run')assert.ok(chatStarted);
    return {task_id:'preview',state:'done'};
  };
  const chat=async options=>{
    assert.equal(options.writeEnabled,false);
    assert.equal(options.request.operation,'chat');
    chatStarted=true;
    await options.sleep(0);
    await options.sleep(0);
    return {task_id:'normal-chat',state:'done'};
  };
  const result=await l32ConcurrencyAcceptance({db:{},owner:'owner',secret:'test-only',
    args:{scope:'read',task:CONCURRENCY_QUESTION,request_key:'acceptance-test'},call,chat});
  assert.deepEqual(calls.map(c=>c.name),['yuexi_task_submit','yuexi_task_run','yuexi_task_status']);
  assert.deepEqual(result.concurrency_chat,{task_id:'normal-chat',state:'done'});
});

test('write scope rejected and an observed completed chat cannot replay a phase',async()=>{
  let count=0;
  const args={scope:'write',task:CONCURRENCY_QUESTION,request_key:'acceptance-test'};
  await assert.rejects(l32ConcurrencyAcceptance({args,call:async()=>{count++;}}));
  assert.equal(count,0);
  const names=[];
  const result=await l32ConcurrencyAcceptance({args:{...args,scope:'read'},
    call:async ({name})=>{names.push(name);return {task_id:'preview',state:'done',step:1};},
    chat:async()=>({task_id:'chat',state:'done'})});
  assert.equal(result.state,'done');
  assert.deepEqual(names,['yuexi_task_submit','yuexi_task_status']);
});
