import {sign,verify} from './control-protocol.mjs';
export const REME_PROTOCOL='yuexi-reme-task-v1';
export async function remeExchange({secret,owner,phase,payload={},grant,fetcher=fetch,clock=()=>Date.now()/1000,timeoutMs=15000}){
 const nonce=crypto.randomUUID();
 const body=JSON.stringify({protocol:REME_PROTOCOL,phase,owner,timestamp:clock(),grant,...payload});
 if(new TextEncoder().encode(body).length>8192)throw Error('reme_request_size');
 const signature=await sign(secret,`mio-yuexi-reme-${phase}-v1\n`+body);
 const response=await fetcher('https://control.clemio.top/yuexi',{method:'POST',redirect:'manual',
  signal:AbortSignal.timeout(timeoutMs),body,headers:{'content-type':'application/json',
  'x-mio-yuexi-signature':signature,'x-mio-yuexi-nonce':nonce}});
 if(!response.ok)throw Error('reme_transport_refused');
 const reader=response.body?.getReader();if(!reader)throw Error('reme_invalid_response');
 const chunks=[];let length=0;
 while(true){const p=await reader.read();if(p.done)break;length+=p.value.length;
  if(length>16000){await reader.cancel();throw Error('reme_response_size');}chunks.push(p.value);}
 const bytes=new Uint8Array(length);let offset=0;for(const c of chunks){bytes.set(c,offset);offset+=c.length;}
 const raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
 if(!await verify(secret,'mio-yuexi-reply-v1\n'+nonce+'\n'+raw,response.headers.get('x-mio-yuexi-response')))throw Error('reme_invalid_response');
 const result=JSON.parse(raw);
 if(!result||result.protocol!==REME_PROTOCOL||result.phase!==phase||result.owner!==owner||
  typeof result.state!=='string')throw Error('reme_invalid_response');
 // A signed task failure is an observable durable outcome, not a transport refusal.
 if(result.error&&!(typeof result.task_id==='string'&&['uncertain','failed'].includes(result.state)))throw Error(['not_found','denied','conflict','expired','busy'].includes(result.error)?'reme_'+result.error:'reme_refused');
 return result;
}
