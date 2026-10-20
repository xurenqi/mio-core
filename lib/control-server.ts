import {env} from 'cloudflare:workers';
import {canonical,sha,sign,verify,exact,uuid,hex,validateResult,normalize} from './control-protocol.mjs';
import {json,readBody} from './mio-server';
function db() {if(!env.DB)throw Error('storage_unavailable');return env.DB;}
const now=()=>Math.floor(Date.now()/1000);
export async function actor(request:Request) {
  const id=request.headers.get('oai-authenticated-user-id');
  const email=request.headers.get('oai-authenticated-user-email');
  if(!id||!email||!env.MIO_CONTROL_OWNER_EMAIL||email.toLowerCase()!==env.MIO_CONTROL_OWNER_EMAIL.toLowerCase())throw Error('owner_required');
  return sha(id);
}
export async function controlTool(request:Request,name:string,args:unknown) {
  const owner=await actor(request);const normalized=normalize(name,args);
  if(name==='get_server_job_result') {
    const row=await db().prepare('SELECT job_id,status,result_json,created_at,expires_at FROM control_jobs WHERE job_id=? AND actor_hash=?').bind(normalized.job_id,owner).first<any>();
    if(!row)throw Error('job_not_found');
    return {...row,status:row.status==='pending'&&row.expires_at<now()?'expired':row.status==='leased'&&row.expires_at+150<now()?'uncertain':row.status,result:row.result_json?JSON.parse(row.result_json):null,result_json:undefined};
  }
  const {operation,payload,request_key}=normalized;
  if(!env.MIO_CONTROL_SECRET)throw Error('control_not_configured');
  const payload_json=canonical(payload), hash=await sha(canonical({operation,payload}));
  let row=await db().prepare('SELECT job_id,payload_sha256,status FROM control_jobs WHERE actor_hash=? AND request_key=?').bind(owner,request_key).first<any>();
  if(row){if(row.payload_sha256!==hash)throw Error('request_key_conflict');return row;}
  await db().prepare("UPDATE control_jobs SET status='uncertain',finished_at=? WHERE status='leased' AND expires_at<?").bind(now(),now()-150).run();
  await db().prepare("DELETE FROM control_jobs WHERE status NOT IN ('pending','leased') AND finished_at < ?").bind(now()-86400).run();
  const id=crypto.randomUUID(),created=now();
  await db().prepare("INSERT OR IGNORE INTO control_jobs (job_id,actor_hash,request_key,operation,payload_json,payload_sha256,status,created_at,expires_at) SELECT ?,?,?,?,?,?,'pending',?,? WHERE (SELECT count(*) FROM control_jobs WHERE actor_hash=? AND status IN ('pending','leased') AND expires_at>?) < 10").bind(id,owner,request_key,operation,payload_json,hash,created,created+180,owner,created).run();
  row=await db().prepare('SELECT job_id,payload_sha256,status FROM control_jobs WHERE actor_hash=? AND request_key=?').bind(owner,request_key).first<any>();
  if(!row)throw Error('queue_full');if(row.payload_sha256!==hash)throw Error('request_key_conflict');
  return {...row,message:'任务已排队；请用 get_server_job_result 确认真实结果。'};
}
export async function machine(request:Request,kind:'poll'|'ack') {
  const pathname='/api/control/'+kind;
  let raw:string;
  try{raw=await readBody(request,524288);}catch{return json({error:'invalid_body'},400);}
  const timestamp=request.headers.get('x-mio-control-timestamp')||'';
  if(!/^\d{10}$/.test(timestamp)||Math.abs(now()-Number(timestamp))>90||!await verify(env.MIO_CONTROL_SECRET,'mio-control-request-v1\n'+timestamp+'\nPOST\n'+pathname+'\n'+raw,request.headers.get('x-mio-control-signature')))return json({error:'unauthorized'},401);
  try {
    const b=JSON.parse(raw);exact(b,kind==='poll'?['schema_version','server_id','nonce']:['schema_version','server_id','nonce','job_id','lease_token','payload_sha256','result']);
    if(b.schema_version!==1||b.server_id!=='singapore-cloud'||!uuid.test(b.nonce))throw Error('invalid_request');
    let response:object;
    if(kind==='ack') {
      if(!uuid.test(b.job_id)||!hex.test(b.lease_token)||!hex.test(b.payload_sha256))throw Error('invalid_ack');validateResult(b.result);
      const result_json=JSON.stringify(b.result);
      const updated=await db().prepare("UPDATE control_jobs SET status=?,result_json=?,finished_at=? WHERE job_id=? AND lease_token=? AND payload_sha256=? AND (status='leased' OR (status='uncertain' AND result_json IS NULL))").bind(b.result.status,result_json,now(),b.job_id,b.lease_token,b.payload_sha256).run();
      const prior=await db().prepare('SELECT result_json FROM control_jobs WHERE job_id=? AND lease_token=? AND payload_sha256=?').bind(b.job_id,b.lease_token,b.payload_sha256).first<any>();
      response={schema_version:1,server_id:b.server_id,nonce:b.nonce,accepted:updated.meta.changes===1||prior?.result_json===result_json};
    } else {
      await db().prepare("UPDATE control_jobs SET status='expired',finished_at=? WHERE status='pending' AND expires_at<?").bind(now(),now()).run();
      const token=(await sha(crypto.randomUUID()+crypto.randomUUID()));
      const row=await db().prepare("UPDATE control_jobs SET status='leased',lease_token=? WHERE job_id=(SELECT job_id FROM control_jobs WHERE status='pending' AND expires_at>=? ORDER BY created_at,job_id LIMIT 1) AND status='pending' RETURNING job_id,request_key,operation,payload_json,payload_sha256,created_at,expires_at,lease_token").bind(token,now()).first<any>();
      response={schema_version:1,server_id:b.server_id,nonce:b.nonce,job:row?{...row,payload:JSON.parse(row.payload_json),payload_json:undefined}:null};
    }
    const body=JSON.stringify(response);
    return new Response(body,{headers:{'Content-Type':'application/json','Cache-Control':'no-store','x-mio-control-signature':await sign(env.MIO_CONTROL_SECRET,'mio-control-response-v1\n'+b.nonce+'\n'+body)}});
  } catch {return json({error:'invalid_control_request'},400);}
}
