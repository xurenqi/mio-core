import {verify} from './control-protocol.mjs';
export const MAX_ARCHIVE=8*1024*1024;
const digestPattern=/^[a-f0-9]{64}$/;
const prefix='starport/archives/';
export function key(id){if(!digestPattern.test(id))throw Error('invalid_id');return prefix+id+'.zip';}
export async function digest(bytes){return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');}
function reply(value,status){return Response.json(value,{status,headers:{'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'}});}
export async function upload(request,env){
  if(!env.BUCKET||!env.MIO_STARPORT_UPLOAD_SECRET)return reply({error:'not_configured'},503);
  const id=request.headers.get('x-starport-sha256')||'';
  const stamp=request.headers.get('x-starport-timestamp')||'';
  if(!digestPattern.test(id)||!/^\d{10}$/.test(stamp)||Math.abs(Date.now()/1000-Number(stamp))>90)return reply({error:'unauthorized'},401);
  const signed='starport-upload-v1\n'+stamp+'\nPOST\n/api/starport/upload\n'+id;
  if(!await verify(env.MIO_STARPORT_UPLOAD_SECRET,signed,request.headers.get('x-starport-signature')))return reply({error:'unauthorized'},401);
  const length=Number(request.headers.get('content-length'));
  if(!Number.isInteger(length)||length<4||length>MAX_ARCHIVE)return reply({error:'archive_size_limit'},413);
  const reader=request.body?.getReader();if(!reader)return reply({error:'empty_body'},400);
  const chunks=[];let size=0;
  try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>length||size>MAX_ARCHIVE){await reader.cancel();return reply({error:'archive_size_limit'},413);}chunks.push(value);}}finally{reader.releaseLock();}
  if(size!==length)return reply({error:'length_mismatch'},400);
  const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length;}
  if(bytes[0]!==80||bytes[1]!==75||bytes[2]!==3||bytes[3]!==4)return reply({error:'zip_required'},400);
  if(await digest(bytes)!==id)return reply({error:'hash_mismatch'},400);
  await env.BUCKET.put(key(id),bytes,{httpMetadata:{contentType:'application/zip'},customMetadata:{sha256:id}});
  return reply({id,bytes:size,sha256:id},200);
}
export async function list(bucket,cursor){
  if(!bucket)return {configured:false,items:[],cursor:null};
  const page=await bucket.list({prefix,limit:50,...(cursor?{cursor}:{})});
  return {configured:true,items:page.objects.filter(o=>/^starport\/archives\/[a-f0-9]{64}\.zip$/.test(o.key)).map(o=>({id:o.key.slice(prefix.length,-4),bytes:o.size})),cursor:page.truncated?page.cursor:null};
}
export async function download(bucket,id){
  let path;try{path=key(id);}catch{return reply({error:'not_found'},404);}
  if(!bucket)return reply({error:'not_configured'},503);
  const object=await bucket.get(path);if(!object)return reply({error:'not_found'},404);
  return new Response(object.body,{headers:{'Content-Type':'application/zip','Content-Disposition':'attachment; filename="starport-'+id.slice(0,16)+'.zip"','Content-Length':String(object.size),'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','X-Archive-SHA256':id}});
}
