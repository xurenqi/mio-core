import {sign,verify,exact} from './control-protocol.mjs';
import {SERVER_ID} from './tencent-protocol.mjs';
export async function fetchTencentStatus(secret,fetcher=fetch){
 const nonce=crypto.randomUUID(),timestamp=String(Math.floor(Date.now()/1000));
 const response=await fetcher('https://control.clemio.top/status',{method:'GET',redirect:'manual',signal:AbortSignal.timeout(10000),headers:{'x-control-timestamp':timestamp,'x-control-nonce':nonce,'x-control-signature':await sign(secret,'tencent-status-request-v1\nGET\n/status\n'+timestamp+'\n'+nonce)}});
 if(response.status!==200)throw Error('upstream_http_'+response.status);
 const reader=response.body?.getReader();if(!reader)throw Error('upstream_empty');
 const chunks=[];let size=0;
 while(true){const {value,done}=await reader.read();if(done)break;size+=value.length;if(size>20000){await reader.cancel();throw Error('upstream_oversized');}chunks.push(value);}
 const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length;}
 const raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
 if(!await verify(secret,'tencent-status-response-v1\n'+nonce+'\n'+raw,response.headers.get('x-control-signature')))throw Error('upstream_bad_signature');
 const s=JSON.parse(raw);exact(s,['server_id','collected_at','uptime_seconds','memory_total_bytes','memory_available_bytes','disk_total_bytes','disk_free_bytes','services']);
 if(s.server_id!==SERVER_ID||!Number.isInteger(s.collected_at)||Math.abs(Number(timestamp)-s.collected_at)>60)throw Error('upstream_invalid_snapshot');
 for(const key of ['uptime_seconds','memory_total_bytes','memory_available_bytes','disk_total_bytes','disk_free_bytes'])if(!Number.isFinite(s[key])||s[key]<0)throw Error('upstream_invalid_snapshot');
 if(s.memory_available_bytes>s.memory_total_bytes||s.disk_free_bytes>s.disk_total_bytes)throw Error('upstream_invalid_snapshot');
 exact(s.services,['memory-core','cloudflared','tencent-control-readonly']);
 if(Object.values(s.services).some(v=>!['active','inactive','failed','unknown'].includes(v)))throw Error('upstream_invalid_snapshot');
 return s;
}
