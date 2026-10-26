import {test} from 'node:test';
import assert from 'node:assert/strict';
import {tencentJobRequest} from '../lib/tencent-job-client.mjs';
import {sign,verify,sha} from '../lib/control-protocol.mjs';
const key='test-job-key-123456789012345678901234567890';
const id=crypto.randomUUID();
const payload={job_id:id};
test('job transport signs exact method path and payload and verifies bound response',async()=>{
 const mock=async(url,o)=>{
  assert.equal(url,'https://control.clemio.top/jobs');assert.equal(o.redirect,'manual');
  const h=o.headers;assert.ok(await verify(key,'tencent-job-request-v1\nPOST\n/jobs\n'+h['x-control-timestamp']+'\n'+h['x-control-nonce']+'\n'+await sha(o.body),h['x-control-signature']));
  const raw=JSON.stringify({server_id:'tencent-43.142.144.10',job_id:id,accepted:true});
  return new Response(raw,{headers:{'x-control-signature':await sign(key,'tencent-job-response-v1\n'+h['x-control-nonce']+'\n'+raw)}});
 };
 assert.equal((await tencentJobRequest(key,'POST','/jobs',payload,mock)).accepted,true);
 await assert.rejects(tencentJobRequest(key,'POST','/jobs',payload,async()=>new Response('{}')));
 await assert.rejects(tencentJobRequest(key,'GET','/jobs/'+id,null,async()=>new Response(null,{status:302,headers:{Location:'https://elsewhere.test'}})));
 await assert.rejects(tencentJobRequest(key,'GET','https://elsewhere.test',null,mock));
});
