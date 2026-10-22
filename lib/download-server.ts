import {env} from 'cloudflare:workers';
import {actor} from './control-server';
import {download,list,upload} from './starport.mjs';
const denied=()=>Response.json({error:'owner_required'},{status:403,headers:{'Cache-Control':'no-store'}});
export async function listDownloads(request:Request){
  try{await actor(request);}catch{return denied();}
  const cursor=new URL(request.url).searchParams.get('cursor');
  if(cursor&&cursor.length>2048)return Response.json({error:'invalid_cursor'},{status:400});
  return Response.json(await list(env.BUCKET,cursor),{headers:{'Cache-Control':'private, no-store'}});
}
export async function downloadArchive(request:Request,id:string){
  try{await actor(request);}catch{return denied();}
  return download(env.BUCKET,id);
}
export async function uploadArchive(request:Request){return upload(request,env);}
