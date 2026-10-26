import {sign,verify,sha,uuid,exact} from './control-protocol.mjs';
import {SERVER_ID} from './tencent-protocol.mjs';
export async function tencentJobRequest(secret,method,path,payload,fetcher=fetch){
 if(!((method==='POST'&&path==='/jobs')||(method==='GET'&&path.startsWith('/jobs/')&&uuid.test(path.slice(6)))))throw Error('invalid_job_path');
 const nonce=crypto.randomUUID(),timestamp=String(Math.floor(Date.now()/1000)),body=payload?JSON.stringify(payload):'';
 const signature=await sign(secret,'tencent-job-request-v1\n'+method+'\n'+path+'\n'+timestamp+'\n'+nonce+'\n'+await sha(body));
 const response=await fetcher('https://control.clemio.top'+path,{method,redirect:'manual',signal:AbortSignal.timeout(10000),headers:{'Content-Type':'application/json','x-control-timestamp':timestamp,'x-control-nonce':nonce,'x-control-signature':signature},...(method==='POST'?{body}:{})});
 if(response.status!==200)throw Error('job_upstream_'+response.status);
 const reader=response.body?.getReader();if(!reader)throw Error('job_empty_response');
 const chunks=[];let size=0;
 while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>45000){await reader.cancel();throw Error('job_oversized_response');}chunks.push(value);}
 const bytes=new Uint8Array(size);let offset=0;for(const c of chunks){bytes.set(c,offset);offset+=c.length;}
 const raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
 if(!await verify(secret,'tencent-job-response-v1\n'+nonce+'\n'+raw,response.headers.get('x-control-signature')))throw Error('job_bad_response_signature');
 const data=JSON.parse(raw),id=method==='POST'?payload.job_id:path.slice(6);
 if(data.server_id!==SERVER_ID||data.job_id!==id)throw Error('job_wrong_identity');
 if(method==='POST'){
  exact(data,['server_id','job_id','accepted']);if(data.accepted!==true)throw Error('job_not_accepted');
 }else{
  exact(data,['server_id','job_id','status','payload_sha256','result']);
  if(!['queued','running','succeeded','failed','timed_out','uncertain','not_found'].includes(data.status))throw Error('job_invalid_status');
  if(data.result!==null){
   const r=data.result;exact(r,['status','exit_code','stdout','stderr','truncated','started_at','finished_at']);
   if(r.status!==data.status||!['succeeded','failed','timed_out','uncertain'].includes(r.status)||!(r.exit_code===null||Number.isInteger(r.exit_code))||typeof r.stdout!=='string'||typeof r.stderr!=='string'||new TextEncoder().encode(r.stdout+r.stderr).length>32768||typeof r.truncated!=='boolean'||!Number.isInteger(r.started_at)||!Number.isInteger(r.finished_at)||r.finished_at<r.started_at)throw Error('job_invalid_result');
  }
 }
 return data;
}
