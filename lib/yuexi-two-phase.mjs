import {canonical,sha,sign,verify,exact} from './control-protocol.mjs';
import {registerYuexiDispatch,SYNTHETIC_CONVERSATION} from './yuexi-dispatch.mjs';

export const PROTOCOL='yuexi-memory-v2';
const endpoint='https://control.clemio.top/yuexi';
const statuses=['included','empty','unavailable','no_budget','disabled'];
const read=(db,owner,key)=>db.prepare('SELECT * FROM yuexi_pilot_requests WHERE owner=? AND request_key=?').bind(owner,key).first();
const binding=row=>({owner:row.owner,request_key:row.request_key,conversation:SYNTHETIC_CONVERSATION,
 body_sha256:row.body_sha256,nonce:row.nonce,grant_revision:row.grant_revision});
const pending=()=>({state:'running',answer:null,memory_status:'not_run'});

export async function pilotTransport({secret,phase,payload,fetcher=fetch,clock=()=>Date.now()/1000}) {
 const body=JSON.stringify({protocol:PROTOCOL,phase,timestamp:Math.floor(clock()),...payload});
 if(new TextEncoder().encode(body).length>8192)throw Error('pilot_request_too_large');
 const nonce=crypto.randomUUID();
 const signature=await sign(secret,`mio-yuexi-${phase}-v2\n`+body);
 const response=await fetcher(endpoint,{method:'POST',redirect:'manual',signal:AbortSignal.timeout(15000),body,
  headers:{'content-type':'application/json','x-mio-yuexi-signature':signature,'x-mio-yuexi-nonce':nonce}});
 if(!response.ok)throw Error('pilot_transport_refused');
 const reader=response.body?.getReader();if(!reader)throw Error('pilot_invalid_response');
 let count=0;const chunks=[];
 while(true){const p=await reader.read();if(p.done)break;count+=p.value.length;
  if(count>16000){await reader.cancel();throw Error('pilot_response_too_large');}chunks.push(p.value);}
 const bytes=new Uint8Array(count);let offset=0;for(const c of chunks){bytes.set(c,offset);offset+=c.length;}
 const raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
 if(!await verify(secret,'mio-yuexi-reply-v1\n'+nonce+'\n'+raw,response.headers.get('x-mio-yuexi-response')))
  throw Error('pilot_invalid_response');
 const r=JSON.parse(raw);
 exact(r,['protocol','phase','binding','preparation_id','digest','expires','state','memory_status','answer']);
 if(r.protocol!==PROTOCOL||r.phase!==phase||canonical(r.binding)!==canonical(payload.binding)||
  !['prepared','dispatching','done','uncertain','expired','missing'].includes(r.state)||
  !statuses.includes(r.memory_status)||!(r.answer===null||typeof r.answer==='string')||
  (r.state!=='done'&&r.answer!==null)||!Number.isInteger(r.expires))throw Error('pilot_invalid_response');
 if(r.state!=='missing'&&(!/^[a-f0-9]{32}$/.test(r.preparation_id)||!/^[a-f0-9]{64}$/.test(r.digest)))throw Error('pilot_invalid_response');
 if(payload.preparation_id&&(r.preparation_id!==payload.preparation_id||r.digest!==payload.digest||r.expires!==payload.expires))
  throw Error('pilot_receipt_conflict');
 return r;
}

export async function callYuexiTwoPhase({db,owner,secret,request,fetcher=fetch,clock=()=>Date.now()/1000}) {
 if(request.operation!=='chat'||request.conversation_id!==SYNTHETIC_CONVERSATION)throw Error('outside_pilot');
 const key=request.request_key,original=JSON.stringify({owner,request}),hash=await sha(original);
 let row=await read(db,owner,key);const now=()=>Math.floor(clock());
 const grant=await db.prepare('SELECT enabled,limited,expires,revision FROM yuexi_grants WHERE owner=?').bind(owner).first();
 if(!grant||grant.enabled!==1||(grant.limited!==0&&grant.expires<=now()))return {state:'authorization_required',answer:null};
 if(row&&row.body_sha256!==hash)return {state:'request_key_conflict',answer:null};
 if(row&&row.grant_revision!==grant.revision+1)return {state:'authorization_required',answer:null};
 let winner=false;
 if(!row){
  const nonce=crypto.randomUUID().replaceAll('-','');
  const inserted=await db.prepare(`INSERT OR IGNORE INTO yuexi_pilot_requests
   (owner,request_key,original_json,body_sha256,nonce,grant_revision,expires,state)
   SELECT ?,?,?,?,?,revision+1,?,'preparing' FROM yuexi_grants WHERE owner=? AND enabled=1
   AND (limited=0 OR expires>?) AND (SELECT count(*) FROM yuexi_pilot_requests)<128 RETURNING nonce`)
   .bind(owner,key,original,hash,nonce,now()+25,owner,now()).first();
  row=await read(db,owner,key);winner=inserted?.nonce===nonce;
  if(!row)return {state:'failed',answer:null};
  if(row.body_sha256!==hash)return {state:'request_key_conflict',answer:null};
 }
 if(row.result_json)return JSON.parse(row.result_json);
 if(row.state==='preparing'&&row.expires<=now()){
  await db.prepare("UPDATE yuexi_pilot_requests SET state='uncertain' WHERE owner=? AND request_key=? AND state='preparing'").bind(owner,key).run();
  row.state='uncertain';
 }
 const b=binding(row);
 const finish=async receipt=>{
  const result={state:receipt.state==='done'?'done':receipt.state==='expired'?'failed':'uncertain',
   answer:receipt.answer,memory_status:receipt.memory_status};
  await db.prepare('UPDATE yuexi_pilot_requests SET state=?,result_json=? WHERE owner=? AND request_key=?')
   .bind(result.state,JSON.stringify(result),owner,key).run();return result;
 };
 if(['committing','uncertain','authorizing'].includes(row.state)){
  // Reconcile only. Never send commit again after an ambiguous network result.
  try {const receipt=await pilotTransport({secret,phase:'receipt',payload:{binding:b},fetcher,clock});
   return receipt.state==='done'||receipt.state==='expired'?finish(receipt):{state:'uncertain',answer:null,memory_status:receipt.memory_status};
  }catch{return {state:'uncertain',answer:null};}
 }
 if(row.state==='denied')return {state:'authorization_required',answer:null};
 if(!winner&&row.state==='preparing')return pending();
 try {
  if(winner){
   if(!await registerYuexiDispatch(db,owner,key,original,b.nonce,now()))throw Error('pilot_authorization_changed');
   const prepared=await pilotTransport({secret,phase:'prepare',payload:{binding:b,original,expires:row.expires},fetcher,clock});
   if(prepared.state==='done')return finish(prepared);
   if(prepared.state!=='prepared'||prepared.expires!==row.expires)throw Error('pilot_prepare_failed');
   await db.prepare("UPDATE yuexi_pilot_requests SET state='prepared',preparation_json=? WHERE owner=? AND request_key=? AND state='preparing'")
    .bind(JSON.stringify(prepared),owner,key).run();
   row=await read(db,owner,key);
  }
  const prep=JSON.parse(row.preparation_json);
  const permitExpires=Math.min(prep.expires,now()+5,grant.limited===0?Infinity:grant.expires);
  const payload={binding:b,preparation_id:prep.preparation_id,digest:prep.digest,expires:prep.expires,permit_expires:permitExpires};
  const lock=await db.prepare("UPDATE yuexi_pilot_requests SET state='authorizing',commit_json=? WHERE owner=? AND request_key=? AND state='prepared' RETURNING nonce")
   .bind(JSON.stringify(payload),owner,key).first();
  if(!lock)return pending();
  // This single current-grant CAS is the dispatch admission/linearization point.
  const permitted=await db.prepare(`UPDATE yuexi_dispatch SET consumed=1 WHERE nonce=? AND owner=? AND request_key=?
   AND envelope_sha256=? AND grant_revision=? AND consumed=0 AND expires>? AND ?>?
   AND EXISTS(SELECT 1 FROM yuexi_grants g WHERE g.owner=yuexi_dispatch.owner AND g.revision=yuexi_dispatch.grant_revision
    AND g.enabled=1 AND(g.limited=0 OR (g.expires>? AND g.expires>=?))) RETURNING nonce`)
   .bind(b.nonce,owner,key,hash,b.grant_revision-1,now(),permitExpires,now(),now(),permitExpires).first();
  if(!permitted){await db.prepare("UPDATE yuexi_pilot_requests SET state='denied' WHERE owner=? AND request_key=?").bind(owner,key).run();
   return {state:'authorization_required',answer:null};}
  await db.prepare("UPDATE yuexi_pilot_requests SET state='committing' WHERE owner=? AND request_key=?").bind(owner,key).run();
  const result=await pilotTransport({secret,phase:'commit',payload,fetcher,clock});
  if(result.state==='dispatching'){
   await db.prepare("UPDATE yuexi_pilot_requests SET state='uncertain' WHERE owner=? AND request_key=?").bind(owner,key).run();
   return {state:'uncertain',answer:null,memory_status:result.memory_status};
  }
  return finish(result);
 } catch {
  // Retain identity and original permit; the next request can only reconcile.
  await db.prepare("UPDATE yuexi_pilot_requests SET state='uncertain' WHERE owner=? AND request_key=? AND result_json IS NULL")
   .bind(owner,key).run();
  return {state:'uncertain',answer:null};
 }
}
